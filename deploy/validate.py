#!/usr/bin/env python3
"""Offline checks for deploy/k8s: schema, Pod Security "restricted", and how the pieces connect.

    pip install kubernetes-validate pyyaml && python deploy/validate.py
"""
import pathlib
import re
import string
import sys

import kubernetes_validate
import yaml

ROOT = pathlib.Path(__file__).resolve().parent
SAMPLE = {
    "APP_HOST": "1-2-3-4.sslip.io",
    "SMTP_HOST": "smtp.example.com",
    "SMTP_USER": "portal@example.com",
    "GHCR_OWNER": "owner",
    "IMAGE_TAG": "0123abc",
    "ACME_SERVER": "https://acme-staging-v02.api.letsencrypt.org/directory",
    "LETSENCRYPT_EMAIL": "admin@example.com",
}
# Resource kinds from cert-manager, Traefik and k3s: no schema available offline.
CUSTOM_API = {"cert-manager.io/v1", "traefik.io/v1alpha1", "helm.cattle.io/v1"}
# Read by uvicorn, not by the application settings.
NOT_SETTINGS = {"FORWARDED_ALLOW_IPS"}
# Created outside the manifests (deploy.sh builds it from Parameter Store).
EXTERNAL_SECRETS = {"secret-portal-env"}

errors: list[str] = []


def fail(message: str) -> None:
    errors.append(message)


def name(doc: dict) -> str:
    return f"{doc['kind']}/{doc['metadata']['name']}"


def load() -> list[dict]:
    docs = []
    for path in sorted((ROOT / "k8s").glob("*.yaml")):
        text = string.Template(path.read_text()).substitute(SAMPLE)
        docs += [d for d in yaml.safe_load_all(text) if d]
    return docs


def selects(selector: dict, labels: dict) -> bool:
    if not all(labels.get(k) == v for k, v in selector.get("matchLabels", {}).items()):
        return False
    for expr in selector.get("matchExpressions", []):
        if expr["operator"] != "In" or labels.get(expr["key"]) not in expr["values"]:
            return False
    return True


def check_schema(docs):
    version = kubernetes_validate.latest_version()
    for doc in docs:
        if doc["apiVersion"] in CUSTOM_API:
            continue
        try:
            kubernetes_validate.validate(doc, version, strict=True)
        except kubernetes_validate.ValidationError as exc:
            fail(f"{name(doc)}: {exc.message}")
        except Exception as exc:  # unknown kind or version
            fail(f"{name(doc)}: cannot validate ({exc})")


def containers(pod: dict):
    return pod.get("initContainers", []) + pod["containers"]


def check_pods(docs):
    for doc in (d for d in docs if d["kind"] == "Deployment"):
        pod = doc["spec"]["template"]["spec"]
        pod_sc = pod.get("securityContext", {})
        if pod.get("hostNetwork") or pod.get("hostPID") or pod.get("hostIPC"):
            fail(f"{name(doc)}: uses the host namespaces")
        if pod.get("automountServiceAccountToken") is not False:
            fail(f"{name(doc)}: should not mount a service account token")
        for volume in pod.get("volumes", []):
            if "hostPath" in volume:
                fail(f"{name(doc)}: hostPath volume {volume['name']}")
        volumes = {v["name"] for v in pod.get("volumes", [])}
        for c in containers(pod):
            who = f"{name(doc)}/{c['name']}"
            sc = c.get("securityContext", {})
            if sc.get("allowPrivilegeEscalation") is not False:
                fail(f"{who}: allowPrivilegeEscalation must be false")
            if sc.get("capabilities", {}).get("drop") != ["ALL"] or sc.get("capabilities", {}).get("add"):
                fail(f"{who}: must drop ALL capabilities and add none")
            if sc.get("readOnlyRootFilesystem") is not True:
                fail(f"{who}: root filesystem should be read-only")
            if not (sc.get("runAsNonRoot") or pod_sc.get("runAsNonRoot")):
                fail(f"{who}: runAsNonRoot is not set")
            if (sc.get("seccompProfile") or pod_sc.get("seccompProfile") or {}).get("type") not in ("RuntimeDefault", "Localhost"):
                fail(f"{who}: seccompProfile must be RuntimeDefault")
            if not {"requests", "limits"} <= set(c.get("resources", {})):
                fail(f"{who}: set resource requests and limits")
            if c["image"].endswith(":latest") or ":" not in c["image"].rsplit("/", 1)[-1]:
                fail(f"{who}: pin the image tag ({c['image']})")
            for mount in c.get("volumeMounts", []):
                if mount["name"] not in volumes:
                    fail(f"{who}: mounts undefined volume {mount['name']}")


def check_wiring(docs):
    configmaps = {d["metadata"]["name"] for d in docs if d["kind"] == "ConfigMap"}
    pvcs = {d["metadata"]["name"] for d in docs if d["kind"] == "PersistentVolumeClaim"}
    services = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Service"}
    deployments = [d for d in docs if d["kind"] == "Deployment"]
    pods = {name(d): d["spec"]["template"]["metadata"]["labels"] for d in deployments}

    for d in deployments:
        labels = d["spec"]["template"]["metadata"]["labels"]
        if not selects(d["spec"]["selector"], labels):
            fail(f"{name(d)}: selector does not match its own pods")
        pod = d["spec"]["template"]["spec"]
        for v in pod.get("volumes", []):
            claim = v.get("persistentVolumeClaim", {}).get("claimName")
            if claim and claim not in pvcs:
                fail(f"{name(d)}: claim {claim} is not defined")
        for c in containers(pod):
            for ref in c.get("envFrom", []):
                if "configMapRef" in ref and ref["configMapRef"]["name"] not in configmaps:
                    fail(f"{name(d)}: config map {ref['configMapRef']['name']} is not defined")
                if "secretRef" in ref and ref["secretRef"]["name"] not in EXTERNAL_SECRETS:
                    fail(f"{name(d)}: secret {ref['secretRef']['name']} is not expected")

    container_ports = {}
    for d in deployments:
        for c in d["spec"]["template"]["spec"]["containers"]:
            for p in c.get("ports", []):
                container_ports.setdefault(name(d), {})[p["name"]] = p["containerPort"]

    service_port = {}
    for s in services.values():
        sel = s["spec"]["selector"]
        owners = [n for n, labels in pods.items() if all(labels.get(k) == v for k, v in sel.items())]
        if len(owners) != 1:
            fail(f"{name(s)}: selector matches {len(owners)} deployments")
            continue
        for p in s["spec"]["ports"]:
            target = container_ports.get(owners[0], {}).get(p["targetPort"])
            if target is None:
                fail(f"{name(s)}: targetPort {p['targetPort']} is not a container port of {owners[0]}")
            service_port[(s["metadata"]["name"], p["port"])] = target

    for ing in (d for d in docs if d["kind"] == "Ingress"):
        for rule in ing["spec"]["rules"]:
            for path in rule["http"]["paths"]:
                svc = path["backend"]["service"]
                if (svc["name"], svc["port"]["number"]) not in service_port:
                    fail(f"{name(ing)}: backend {svc['name']}:{svc['port']['number']} does not exist")

    allowed_ports = {}
    for np in (d for d in docs if d["kind"] == "NetworkPolicy"):
        selector = np["spec"]["podSelector"]
        matched = [n for n, labels in pods.items() if selects(selector, labels)]
        solver = selector.get("matchLabels", {}).get("acme.cert-manager.io/http01-solver")
        if not matched and not solver and selector:
            fail(f"{name(np)}: selects no pods")
        for rule in np["spec"].get("ingress", []):
            for n in matched:
                allowed_ports.setdefault(n, set()).update(p["port"] for p in rule.get("ports", []))
    for n, ports in container_ports.items():
        for port in ports.values():
            if port not in allowed_ports.get(n, set()):
                fail(f"{n}: port {port} is not reachable under the network policies")


def check_settings(docs):
    config = (ROOT.parent / "backend/app/core/config.py").read_text()
    body = config.split("class Settings", 1)[1]
    fields = {m.upper() for m in re.findall(r"^    ([a-z][a-z0-9_]*)\s*:", body, re.M)}
    keys = set()
    for d in docs:
        if d["kind"] == "ConfigMap":
            keys |= set(d["data"])
    for key in sorted(keys - NOT_SETTINGS - fields):
        fail(f"ConfigMap key {key} is not a setting of the application")
    for key in ("TOTP_ENCRYPTION_KEY", "SECRET_ENCRYPTION_KEY", "SMTP_PASSWORD"):
        if key not in fields:
            fail(f"secret key {key} is not a setting of the application")


def main() -> int:
    docs = load()
    check_schema(docs)
    check_pods(docs)
    check_wiring(docs)
    check_settings(docs)
    for message in errors:
        print("FAIL", message)
    print(f"{len(docs)} resources checked, {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
