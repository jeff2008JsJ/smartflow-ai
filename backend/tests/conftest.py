import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="smartflow-tests-")
os.environ.update({"DATABASE_URL": f"sqlite:///{TMP}/test.db", "UPLOAD_DIR": f"{TMP}/uploads", "SCHEDULER_ENABLED": "false",
                   "JWT_SECRET_KEY": "test-secret-key-with-more-than-32-characters", "MODEL_API_KEY": ""})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.ratelimit import demo_limiter, login_limiter, reset_limiter  # noqa: E402

PASSWORD = "senha-forte-123"


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    login_limiter.reset()
    reset_limiter.reset()
    demo_limiter.reset()
    with TestClient(app) as c:
        yield c


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def owner(client):
    r = client.post("/api/v1/auth/register-company", json={"company_name": "Dona da Plataforma", "name": "Ana Dona", "email": "ana@dona.com", "password": PASSWORD})
    assert r.status_code == 201
    return auth(r.json()["access_token"])


def make_client_company(client, owner, name: str, email: str, plan: str = "free") -> dict:
    r = client.post("/api/v1/platform/companies", headers=owner, json={"company_name": name, "admin_name": f"Admin {name}", "admin_email": email, "admin_password": PASSWORD, "plan": plan})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    return auth(r.json()["access_token"])


@pytest.fixture()
def tenants(client, owner):
    return make_client_company(client, owner, "Empresa A", "a@empresa-a.com", "pro"), make_client_company(client, owner, "Empresa B", "b@empresa-b.com", "pro")


def invite_user(client, admin, email: str, role: str) -> dict:
    r = client.post("/api/v1/users/invitations", headers=admin, json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    token = r.json()["invite_url"].split("convite=")[1]
    r = client.post("/api/v1/auth/accept-invite", json={"token": token, "name": f"Pessoa {role}", "password": PASSWORD})
    assert r.status_code == 201, r.text
    return auth(r.json()["access_token"])
