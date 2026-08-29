#!/usr/bin/env python3
"""
Secure First-Time Admin User Creation Script.

Creates or updates an administrator user account in PostgreSQL / SQLite.
Supports:
  1. Interactive prompts with hidden password entry (getpass)
  2. Command-line flags (--email, --password, --name)
  3. Environment variables (INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_PASSWORD)

Password requirements:
  - Minimum 8 characters
  - At least one letter
  - At least one digit
"""

import argparse
import getpass
import os
import sys

# Ensure backend root is on sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
ROOT_DIR = os.path.abspath(os.path.join(BACKEND_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from dotenv import load_dotenv  # noqa: E402

# Try loading from backend/.env first, then root .env
if os.path.exists(os.path.join(BACKEND_DIR, ".env")):
    load_dotenv(os.path.join(BACKEND_DIR, ".env"))
elif os.path.exists(os.path.join(ROOT_DIR, ".env")):
    load_dotenv(os.path.join(ROOT_DIR, ".env"))

from sqlalchemy import select  # noqa: E402
from app.core.database import Base, SessionLocal, sync_engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402


def validate_password_strength(password: str) -> None:
    """Enforce minimum password complexity."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password.encode("utf-8")) > 72:
        raise ValueError("Password exceeds bcrypt 72-byte limit.")
    if not any(ch.isalpha() for ch in password):
        raise ValueError("Password must contain at least one letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must contain at least one digit.")


def create_or_update_admin(email: str, password: str, full_name: str = "NOC Administrator") -> None:
    """Create or update the administrator account in the database."""
    validate_password_strength(password)

    # Ensure tables exist
    Base.metadata.create_all(bind=sync_engine)

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        hashed = hash_password(password)

        if user:
            user.hashed_password = hashed
            user.role = UserRole.ADMIN
            user.is_active = True
            if full_name:
                user.full_name = full_name
            db.commit()
            print(f"[OK] Existing user '{email}' updated to ADMIN with new password.")
        else:
            new_user = User(
                email=email,
                full_name=full_name or "NOC Administrator",
                hashed_password=hashed,
                role=UserRole.ADMIN,
                is_active=True,
            )
            db.add(new_user)
            db.commit()
            print(f"[OK] Admin user '{email}' created successfully.")


def main():
    parser = argparse.ArgumentParser(description="Create or update the NOC Platform administrator account.")
    parser.add_argument("--email", help="Administrator email address (or INITIAL_ADMIN_EMAIL env var)")
    parser.add_argument("--password", help="Administrator password (or INITIAL_ADMIN_PASSWORD env var)")
    parser.add_argument("--name", default="NOC Administrator", help="Full name for the administrator")
    args = parser.parse_args()

    email = args.email or os.environ.get("INITIAL_ADMIN_EMAIL")
    password = args.password or os.environ.get("INITIAL_ADMIN_PASSWORD")
    full_name = args.name or os.environ.get("INITIAL_ADMIN_NAME", "NOC Administrator")

    # Prompt interactively if missing
    if not email:
        try:
            email = input("Admin Email: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nAborted.")
            sys.exit(1)

    if not email:
        print("[ERROR] Email is required.", file=sys.stderr)
        sys.exit(1)

    if not password:
        try:
            password = getpass.getpass("Admin Password (min 8 chars, 1 letter, 1 digit): ")
            password_confirm = getpass.getpass("Confirm Admin Password: ")
            if password != password_confirm:
                print("[ERROR] Passwords do not match.", file=sys.stderr)
                sys.exit(1)
        except (KeyboardInterrupt, EOFError):
            print("\nAborted.")
            sys.exit(1)

    try:
        create_or_update_admin(email=email, password=password, full_name=full_name)
    except ValueError as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[ERROR] Failed to create admin user: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
