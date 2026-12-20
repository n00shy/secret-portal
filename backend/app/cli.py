import argparse
import getpass
from datetime import datetime, timezone

import pyotp
import qrcode
from sqlalchemy import func, select, update

from app.core.security import encrypt_totp_secret, hash_password
from app.db import SessionLocal
from app.models import User, UserSession


def enroll_totp(email: str) -> str:
    """Show a QR code and return a new secret only after the user proves their app produces valid codes."""
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    uri = totp.provisioning_uri(name=email, issuer_name="Secret Portal")
    qr = qrcode.QRCode(border=1)
    qr.add_data(uri)
    qr.make()
    print("\nScan this QR code with your authenticator app (delete any old Secret Portal entry first):\n")
    qr.print_ascii(invert=True)
    print(f"\nOr enter this setup key by hand (time-based): {secret}")
    for _ in range(3):
        code = input("\nEnter the 6-digit code your app shows now: ").strip()
        if totp.verify(code, valid_window=1):
            return secret
        print("That code is wrong. Check the phone clock and that the entry is the new one.")
    raise SystemExit("Not saved: the app never produced a valid code. Nothing was changed.")


def create_admin(email: str) -> None:
    if not email or "@" not in email:
        raise SystemExit("A valid admin email address is required.")

    password = getpass.getpass("Admin password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm admin password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")

    try:
        password_hash = hash_password(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)):
            raise SystemExit("Bootstrap is disabled because the database already contains users.")

    totp_secret = enroll_totp(email.strip().lower())
    encrypted_totp_secret = encrypt_totp_secret(totp_secret)

    with SessionLocal() as db:
        user = User(
            email=email.strip().lower(),
            password_hash=password_hash,
            role="admin",
            is_active=True,
            totp_secret=encrypted_totp_secret,
        )
        db.add(user)
        db.commit()

    print("\nAdmin account created. Your authenticator is confirmed and active.")


def reset_admin_totp(email: str) -> None:
    """Issue a new authenticator secret for an admin who lost theirs. Run on the node only."""
    email = email.strip().lower()
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email, User.role == "admin")) is None:
            raise SystemExit("No admin with that email.")

    totp_secret = enroll_totp(email)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email, User.role == "admin"))
        user.totp_secret = encrypt_totp_secret(totp_secret)
        user.last_totp_step = None
        # Anyone signed in with the old authenticator is signed out.
        db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        db.commit()

    print("\nThe new authenticator is confirmed and active. Old sessions were signed out.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Secret Portal administrative commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    admin_parser = subparsers.add_parser("create-admin")
    admin_parser.add_argument("--email", required=True)
    reset_parser = subparsers.add_parser("reset-admin-totp")
    reset_parser.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.command == "create-admin":
        create_admin(args.email)
    elif args.command == "reset-admin-totp":
        reset_admin_totp(args.email)


if __name__ == "__main__":
    main()
