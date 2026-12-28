import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.getenv("VYAPARTRACK_DB_URL", f"sqlite:///{(DATABASE_DIR / 'vypartrack.db').as_posix()}")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True)

if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

# Incremental columns added after initial schema creation for existing SQLite databases.
_SQLITE_COLUMN_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "products": [
        ("image_url", "VARCHAR(500) DEFAULT ''"),
        ("available_sizes", "VARCHAR(200) DEFAULT ''"),
    ],
    "sale_items": [
        ("selected_size", "VARCHAR(40) DEFAULT ''"),
    ],
    "users": [
        ("phone", "VARCHAR(30) DEFAULT ''"),
        ("business_title", "VARCHAR(80) DEFAULT ''"),
        ("avatar_url", "VARCHAR(500) DEFAULT ''"),
    ],
    "stock_batches": [
        ("size", "VARCHAR(40) DEFAULT ''"),
    ],
    "sales": [
        ("store_customer_id", "INTEGER"),
    ],
}

_SQLITE_UNIQUE_INDEXES: list[tuple[str, str, str]] = [
    ("uq_product_store_sku", "products", "store_id, sku"),
    ("uq_vendor_product", "vendor_products", "vendor_id, product_id"),
]


class Base(DeclarativeBase):
    """Declarative SQLAlchemy ORM base class."""


def get_db():
    """Yield a scoped SQLAlchemy session per request, rolling back on unhandled exceptions."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _apply_sqlite_column_migrations() -> None:
    """Idempotently add incremental schema columns missing from pre-existing SQLite databases."""
    with engine.begin() as connection:
        for table_name, columns in _SQLITE_COLUMN_MIGRATIONS.items():
            existing_columns = {
                column_row[1]
                for column_row in connection.exec_driver_sql(f"PRAGMA table_info({table_name})").fetchall()
            }
            for column_name, column_definition in columns:
                if column_name not in existing_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
                    )
        for index_name, table_name, columns_sql in _SQLITE_UNIQUE_INDEXES:
            connection.exec_driver_sql(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {table_name} ({columns_sql})"
            )


def init_db() -> None:
    """Create SQLAlchemy tables and apply lightweight SQLite column migrations."""
    import database.models  # noqa: F401 - Registers ORM models on Base.metadata before create_all.

    Base.metadata.create_all(bind=engine)
    if DATABASE_URL.startswith("sqlite"):
        _apply_sqlite_column_migrations()
