"""Create the application database/account, then apply Alembic migrations.

Run from backend/: python scripts/init_mysql.py
The administrator password is read only from MYSQL_ROOT_PASSWORD.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))


def provision_database(settings, root_password: str) -> None:
    import pymysql

    database = settings.mysql_database
    if not re.fullmatch(r"[A-Za-z0-9_]+", database):
        raise ValueError("MYSQL_DATABASE must contain only letters, digits and underscores")
    if not root_password:
        raise ValueError("Set MYSQL_ROOT_PASSWORD before running database initialization")
    with pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=os.getenv("MYSQL_ROOT_USER", "root"),
        password=root_password,
        charset="utf8mb4",
        autocommit=True,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{database}` CHARACTER SET utf8mb4")
            # Local deployments use a local MySQL account; do not overwrite an
            # existing account's password on subsequent setup runs.
            account_host = os.getenv("MYSQL_APP_ACCOUNT_HOST", "localhost")
            cursor.execute(
                "CREATE USER IF NOT EXISTS %s@%s IDENTIFIED BY %s",
                (settings.mysql_user, account_host, settings.mysql_password),
            )
            cursor.execute(
                f"GRANT ALL PRIVILEGES ON `{database}`.* TO %s@%s",
                (settings.mysql_user, account_host),
            )


def migrate_and_seed() -> None:
    from alembic import command
    from alembic.config import Config
    from app.auth import seed_users
    from app.database import SessionLocal

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    command.upgrade(config, "head")
    with SessionLocal() as session:
        seed_users(session)


def main() -> None:
    from app.config import settings

    provision_database(settings, os.getenv("MYSQL_ROOT_PASSWORD", ""))
    migrate_and_seed()
    print("MySQL application account, migrations and login accounts are ready.")


if __name__ == "__main__":
    main()
