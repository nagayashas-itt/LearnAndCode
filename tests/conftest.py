from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

VYAPARTRACK_ROOT = str(Path(__file__).resolve().parent.parent)
if VYAPARTRACK_ROOT not in sys.path:
    sys.path.insert(0, VYAPARTRACK_ROOT)

from backend.core.security import create_access_token, hash_password
from backend.main import create_app
from database.models import Store, User
from database.sqlalchemy_engine import Base, get_db


def _build_isolated_session_factory(db_file: Path):
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


def _seed_test_actors(session_factory):
    session = session_factory()
    try:
        primary_store = Store(name="Main Clothing Store", city="Branch 1")
        secondary_store = Store(name="Second Branch", city="Branch 2")
        session.add_all([primary_store, secondary_store])
        session.flush()

        admin_user = User(
            name="Admin",
            email="admin@test.in",
            password_hash=hash_password("Pass@123"),
            role="ADMIN",
            store_id=None,
        )
        cashier_user = User(
            name="Cashier1",
            email="c1@test.in",
            password_hash=hash_password("Pass@123"),
            role="CASHIER",
            store_id=primary_store.id,
        )
        customer_user = User(
            name="Customer1",
            email="cust@test.in",
            password_hash=hash_password("Pass@123"),
            role="CUSTOMER",
            store_id=None,
        )
        session.add_all([admin_user, cashier_user, customer_user])
        session.commit()

        return {
            "admin_token": create_access_token(admin_user.id, admin_user.role, admin_user.store_id),
            "cashier_token": create_access_token(cashier_user.id, cashier_user.role, cashier_user.store_id),
            "customer_token": create_access_token(customer_user.id, customer_user.role, customer_user.store_id),
            "customer_id": customer_user.id,
            "store1_id": primary_store.id,
            "store2_id": secondary_store.id,
        }
    finally:
        session.close()


@pytest.fixture()
def test_env(tmp_path):
    """Provision an isolated SQLite database and FastAPI TestClient per test case."""
    session_factory = _build_isolated_session_factory(tmp_path / "test_vypartrack.db")
    seeded = _seed_test_actors(session_factory)
    app = create_app()

    def _override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield {
            "client": client,
            "admin_headers": {"Authorization": f"Bearer {seeded['admin_token']}"},
            "cashier_headers": {"Authorization": f"Bearer {seeded['cashier_token']}"},
            "customer_headers": {"Authorization": f"Bearer {seeded['customer_token']}"},
            "customer_id": seeded["customer_id"],
            "store1_id": seeded["store1_id"],
            "store2_id": seeded["store2_id"],
            "SessionLocal": session_factory,
        }
