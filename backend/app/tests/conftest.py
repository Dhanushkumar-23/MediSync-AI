"""Pytest fixtures using an isolated temporary SQLite test database seeded deterministically."""
import os
import tempfile
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.simulation.seed import seed_database


@pytest.fixture(scope="module")
def test_db_engine():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    url = f"sqlite:///{path}"
    eng = create_engine(url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=eng, future=True)
    db = TestSession()
    try:
        seed_database(db, reset=False)
    finally:
        db.close()
    yield eng, TestSession
    eng.dispose()
    if os.path.exists(path):
        os.remove(path)


@pytest.fixture()
def db_session(test_db_engine):
    _, TestSession = test_db_engine
    db = TestSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(test_db_engine):
    _, TestSession = test_db_engine

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth_header(client: TestClient, username: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
