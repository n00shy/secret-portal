import argparse
import getpass

import pyotp
from sqlalchemy import func, select

from app.core.security import encrypt_totp_secret, hash_password
from app.db import Base, SessionLocal, engine
from app.models import User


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

    Base.metadata.create_all(bind=engine)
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Secret Portal administrative commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    admin_parser = subparsers.add_parser("create-admin")
    admin_parser.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.command == "create-admin":
        create_admin(args.email)


if __name__ == "__main__":
    main()
