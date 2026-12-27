"""Integration test fixtures — exercises the real FastAPI app against a throwaway
Mongo database on the docker-compose Mongo instance (localhost:27017).

IMPORTANT: run this suite in its own process (`pytest tests/integration`), separate
from tests/unit. db.py constructs its Motor client once at import time from
environment variables; if the unit suite (or anything else) imports db/auth/server
first in the same interpreter, this conftest's env vars below would be set too late
and every route test here would silently talk to whatever Mongo the earlier import
saw instead of this throwaway test database.
"""
import os
import sys
import uuid
from pathlib import Path

_BACKEND_DIR = str(Path(__file__).resolve().parents[2])
sys.path.insert(0, _BACKEND_DIR)

_TEST_DB_NAME = f"edtech_ops_pytest_{uuid.uuid4().hex[:8]}"
ADMIN_PASSWORD = "TestAdminPass123"

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ["DB_NAME"] = _TEST_DB_NAME
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-for-integration-tests-only-32b")
os.environ.setdefault("ADMIN_USERNAME", "admin")
os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("ENABLE_API_DOCS", "false")

import pytest
from starlette.testclient import TestClient

import server as server_module


@pytest.fixture(scope="session")
def admin_password():
    return ADMIN_PASSWORD


@pytest.fixture(scope="session")
def client():
    with TestClient(server_module.app) as c:
        yield c
    # Drop the whole throwaway database — a plain sync PyMongo client avoids
    # needing an event loop just for this one teardown call.
    import pymongo
    pymongo.MongoClient(os.environ["MONGO_URL"]).drop_database(_TEST_DB_NAME)


@pytest.fixture(scope="session")
def admin_client(client):
    """A TestClient already authenticated as the seeded admin user — the login
    cookie persists across requests made on this same client instance."""
    r = client.post("/api/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return client


@pytest.fixture(scope="session")
def sync_sessions_col():
    """A plain (non-Motor) PyMongo handle onto the same test database's sessions
    collection — for tests that need to insert data bypassing the API's own
    availability checks (e.g. simulating a pre-existing clash), without touching
    the app's Motor client and its event-loop affinity."""
    import pymongo
    return pymongo.MongoClient(os.environ["MONGO_URL"])[_TEST_DB_NAME]["sessions"]


@pytest.fixture()
def new_program(admin_client):
    """Creates a fresh program (unique name/code per test) and returns its JSON."""
    unique = uuid.uuid4().hex[:8]
    payload = {
        "name": f"IT_Program_{unique}",
        "client": "IT_Client",
        "project_code": f"IT-{unique}",
        "team_member": "IT_Owner",
        "mentors": ["IT_Mentor_A"],
    }
    r = admin_client.post("/api/programs", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def scheduled_program(admin_client, new_program):
    """A program that already has a schedule, which every attendance route requires.
    Its one session is far from the dates the attendance tests use, so it never
    caps their durations. It has its own mentor, so no two tests clash."""
    r = admin_client.post("/api/sessions", json={
        "program_id": new_program["id"], "date": "2026-01-05", "start_time": "10:00",
        "end_time": "11:00", "mentor_name": f"Mentor {new_program['project_code']}", "topic": "Kickoff"})
    assert r.status_code == 200, r.text
    return new_program


class SignedIn:
    """Makes requests as one account through the shared TestClient (Motor allows only one),
    putting the admin's cookies back after each."""
    def __init__(self, client, account, cookies):
        self._client, self.id, self.name, self._cookies = client, account["id"], account["name"], cookies

    def __getattr__(self, method):
        def call(*args, **kwargs):
            saved, self._client.cookies = self._client.cookies, self._cookies
            try:
                return getattr(self._client, method)(*args, **kwargs)
            finally:
                self._client.cookies = saved
        return call


@pytest.fixture(scope="session")
def make_user(admin_client):
    def make(name, role="team_member"):
        username = f"{name.lower()}_{uuid.uuid4().hex[:6]}"
        r = admin_client.post("/api/users", json={"username": username, "password": "TeamPass123",
                                                  "name": name, "role": role})
        assert r.status_code == 200, r.text
        saved, admin_client.cookies = admin_client.cookies, {}
        login = admin_client.post("/api/auth/login", json={"username": username, "password": "TeamPass123"})
        assert login.status_code == 200, login.text
        cookies, admin_client.cookies = admin_client.cookies, saved
        return SignedIn(admin_client, r.json(), cookies)
    return make


@pytest.fixture(scope="session")
def asha(make_user):
    return make_user("Asha")


@pytest.fixture(scope="session")
def ben(make_user):
    return make_user("Ben")


@pytest.fixture(scope="session")
def viewer(make_user):
    return make_user("Vee", role="viewer")


@pytest.fixture()
def make_program(admin_client):
    """make_program(user, [(date, topic, mentor)]) creates a program as that user, with sessions."""
    def make(user, sessions=(), **fields):
        tag = uuid.uuid4().hex[:8]
        r = user.post("/api/programs", json={"name": f"Prog {tag}", "client": "Client", "project_code": tag,
                                             "team_member": "", "mentors": [f"First {tag}"], **fields})
        assert r.status_code == 200, r.text
        p = r.json()
        for day, topic, *mentor in sessions:
            r = user.post("/api/sessions", json={"program_id": p["id"], "date": day, "start_time": "10:00",
                                                 "end_time": "11:00", "topic": topic,
                                                 "mentor_name": mentor[0] if mentor else f"M {topic} {tag}"})
            assert r.status_code == 200, r.text
        return p
    return make
