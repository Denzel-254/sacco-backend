"""Idempotent bootstrap: create the first admin user if none exists.

Usage (inside container):
    python -m scripts.seed_admin

Reads ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_NAME from env.
"""
import os
import sys

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User, UserRole


def main() -> int:
    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.role == UserRole.ADMIN))
        if existing:
            print(f"Admin already exists: {existing.email} — skipping")
            return 0

        email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        password = os.getenv("ADMIN_PASSWORD", "")
        name = os.getenv("ADMIN_NAME", "SACCO Admin")

        if not email or not password:
            print("ERROR: set ADMIN_EMAIL and ADMIN_PASSWORD", file=sys.stderr)
            return 1
        if len(password) < 8:
            print("ERROR: ADMIN_PASSWORD must be at least 8 chars", file=sys.stderr)
            return 1

        admin = User(
            email=email,
            full_name=name,
            hashed_password=hash_password(password),
            role=UserRole.ADMIN,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"Created admin: {email}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
