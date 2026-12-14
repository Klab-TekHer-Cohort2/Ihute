
from getpass import getpass
from sqlalchemy import select

from database import get_db
from models import User
from security import hash_password


def main():
    full_name = input("Admin full name: ").strip()
    email = input("Admin email: ").strip().lower()
    district = input("District: ").strip()

    password = getpass("Create admin password: ")
    confirm = getpass("Confirm admin password: ")

    if not full_name or not email or not district:
        print("Name, email and district are required.")
        return

    if len(password) < 6 or len(password) > 64:
        print("Password must be between 6 and 64 characters.")
        return

    if password != confirm:
        print("Passwords do not match.")
        return

    db_generator = get_db()
    db = next(db_generator)

    try:
        existing = db.scalar(
            select(User).where(User.email == email)
        )

        if existing:
            print("An account with this email already exists.")
            return

        admin = User(
            full_name=full_name,
            email=email,
            password_hash=hash_password(password),
            role="admin",
            district=district,
            sector=None,
            preferred_language="rw",
            active=True,
        )

        db.add(admin)
        db.commit()
        db.refresh(admin)

        print("\nAdmin account created successfully!")
        print("Name:", admin.full_name)
        print("Email:", admin.email)
        print("Role:", admin.role)
        print("Active:", admin.active)

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
        db_generator.close()


if __name__ == "__main__":
    main()
