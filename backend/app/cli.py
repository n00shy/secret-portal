import argparse
import getpass
from datetime import datetime, timezone

import pyotp
from sqlalchemy import func, select, update

from app.core.security import encrypt_totp_secret, hash_password
from app.db import SessionLocal
from app.models import User, UserSession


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

    totp_secret = pyotp.random_base32()
    encrypted_totp_secret = encrypt_totp_secret(totp_secret)

    with SessionLocal() as db:
        user_count = db.scalar(select(func.count()).select_from(User)) or 0
        if user_count:
            raise SystemExit("Bootstrap is disabled because the database already contains users.")
        user = User(
            email=email.strip().lower(),
            password_hash=password_hash,
            role="admin",
            is_active=True,
            totp_secret=encrypted_totp_secret,
        )
        db.add(user)
        db.commit()

    uri = pyotp.TOTP(totp_secret).provisioning_uri(
        name=email.strip().lower(),
        issuer_name="Secret Portal",
    )
    print("\nAdmin account created.")
    print("Add this provisioning URI to an authenticator app now:")
    print(uri)
    print("\nThe TOTP secret is not displayed again. Store your authenticator safely.")


def reset_admin_totp(email: str) -> None:
    """Issue a new authenticator secret for an admin who lost theirs. Run on the node only."""
    email = email.strip().lower()
    totp_secret = pyotp.random_base32()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email, User.role == "admin"))
        if user is None:
            raise SystemExit("No admin with that email.")
        user.totp_secret = encrypt_totp_secret(totp_secret)
        user.last_totp_step = None
        # Anyone signed in with the old authenticator is signed out.
        db.execute(
            update(UserSession)
            .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        db.commit()

    print("\nA new authenticator secret was set. Remove the old Secret Portal entry from your app.")
    print("Add this provisioning URI (or the value after secret=) now:")
    print(pyotp.TOTP(totp_secret).provisioning_uri(name=email, issuer_name="Secret Portal"))
    print("\nThe secret is not displayed again.")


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
