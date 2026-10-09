"""Create the database named in DATABASE_URL if it does not exist yet.

Usage (from the backend directory): python db_setup.py
Then apply the schema with: python -m alembic upgrade head
"""

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import settings


def create_database() -> None:
    url = make_url(settings.database_url)
    database_name = url.database
    # Connect to the server's maintenance database; CREATE DATABASE cannot run inside a transaction.
    engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": database_name},
        ).scalar()
        if exists:
            print(f"Database '{database_name}' already exists.")
            return
        connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        print(f"Database '{database_name}' created.")


if __name__ == "__main__":
    create_database()
