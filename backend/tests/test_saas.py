import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app import database, main, models
from app.config import settings
from app.database import Base
from app.storage import company_dir
from tests.conftest import PASSWORD, auth, invite_user, make_client_company


def test_platform_lists_clients_with_usage(client, owner, tenants):
    companies = client.get("/api/v1/platform/companies", headers=owner).json()
    assert [c["name"] for c in companies] == ["Dona da Plataforma", "Empresa A", "Empresa B"]
    assert companies[0]["plan"] == "enterprise" and companies[1]["usage"]["users"] == 1


def test_free_plan_limits(client, owner):
    c = make_client_company(client, owner, "Pequena", "p@pequena.com", "free")
    for n in range(5):
        assert client.post("/api/v1/automations", headers=c, json={"name": f"A{n}", "action_type": "log"}).status_code == 201
    r = client.post("/api/v1/automations", headers=c, json={"name": "A6", "action_type": "log"})
    assert r.status_code == 402 and "Limite" in r.json()["detail"]
    invite_user(client, c, "u1@pequena.com", "member")
    invite_user(client, c, "u2@pequena.com", "member")
    assert client.post("/api/v1/users/invitations", headers=c, json={"email": "u3@pequena.com", "role": "member"}).status_code == 402
    sub = client.get("/api/v1/company/subscription", headers=c).json()
    assert sub["usage"]["users"] == 3 and sub["limits"]["users"] == 3


def test_upgrade_and_suspend(client, owner):
    c = make_client_company(client, owner, "Cliente", "c@cliente.com", "free")
    pending = client.post("/api/v1/users/invitations", headers=c, json={"email": "novo@cliente.com", "role": "member"}).json()["invite_url"].split("convite=")[1]
    cid = [x for x in client.get("/api/v1/platform/companies", headers=owner).json() if x["name"] == "Cliente"][0]["id"]
    r = client.put(f"/api/v1/platform/companies/{cid}/subscription", headers=owner, json={"plan": "pro", "status": "suspended", "notes": "Fatura em aberto"})
    assert r.json()["plan"] == "pro"
    assert client.get("/api/v1/processes", headers=c).status_code == 403
    assert client.get("/api/v1/auth/me", headers=c).status_code == 403
    r = client.post("/api/v1/auth/login", json={"email": "c@cliente.com", "password": PASSWORD})
    assert r.status_code == 403 and "suspensa" in r.json()["detail"]
    r = client.post("/api/v1/auth/accept-invite", json={"token": pending, "name": "Novo", "password": PASSWORD})
    assert r.status_code == 403
    assert client.post("/api/v1/auth/change-password", headers=c, json={"current_password": PASSWORD, "new_password": PASSWORD + "x"}).status_code == 403
    client.put(f"/api/v1/platform/companies/{cid}/subscription", headers=owner, json={"plan": "pro", "status": "active"})
    assert client.get("/api/v1/processes", headers=c).status_code == 200


def test_owner_cannot_suspend_itself(client, owner):
    r = client.put("/api/v1/platform/companies/1/subscription", headers=owner, json={"plan": "enterprise", "status": "suspended"})
    assert r.status_code == 400


def delete_company(client, headers, company_id, name):
    return client.request("DELETE", f"/api/v1/platform/companies/{company_id}", headers=headers, json={"company_name": name})


@pytest.fixture(params=["current", "pre-deletion-migration", "legacy-no-delete-actions"])
def deletion_app(request, tmp_path, monkeypatch):
    db_file = tmp_path / "deletion.db"
    url = f"sqlite:///{db_file}"
    engine = create_engine(url, connect_args={"check_same_thread": False})
    sessions = sessionmaker(bind=engine, autoflush=False)
    if request.param != "current":
        alembic_bin = Path(sys.executable).parent / "alembic"
        alembic = [str(alembic_bin), "upgrade", "0004"]
        restrictive = request.param == "legacy-no-delete-actions"
        result = subprocess.run(
            alembic + (["--sql"] if restrictive else []),
            cwd=Path(__file__).resolve().parents[1],
            env={"PATH": str(alembic_bin.parent), "DATABASE_URL": url},
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        if restrictive:
            with sqlite3.connect(db_file) as connection:
                connection.executescript(result.stdout.replace(" ON DELETE CASCADE", "").replace(" ON DELETE SET NULL", ""))
            event.listen(engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == int(restrictive)
            assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "0004"
            fk = connection.exec_driver_sql("PRAGMA foreign_key_list(automation_runs)").all()
            assert {row[6] for row in fk} == ({"NO ACTION"} if restrictive else {"CASCADE"})
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setattr(database, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    try:
        with TestClient(main.app) as client:
            yield client, sessions
    finally:
        engine.dispose()


def test_platform_deletes_company_data_and_uploads(deletion_app):
    client, sessions = deletion_app
    r = client.post("/api/v1/auth/register-company", json={
        "company_name": "Dona da Plataforma", "name": "Ana Dona", "email": "ana@dona.com", "password": PASSWORD,
    })
    assert r.status_code == 201, r.text
    owner = auth(r.json()["access_token"])
    kept = make_client_company(client, owner, "Empresa A", "a@empresa-a.com", "pro")
    removed = make_client_company(client, owner, "Empresa B", "b@empresa-b.com", "pro")
    kept_id = client.get("/api/v1/auth/me", headers=kept).json()["company_id"]
    removed_user = client.get("/api/v1/auth/me", headers=removed).json()
    company_id = removed_user["company_id"]
    user_id = removed_user["id"]
    now = models.utcnow()
    with sessions() as db:
        doc = models.Document(company_id=company_id, original_name="removed.xml", stored_name="removed.xml", size_bytes=1, uploaded_by=user_id)
        automation = models.Automation(company_id=company_id, name="Removida", action_type="log", created_by=user_id)
        db.add_all([doc, automation])
        db.flush()
        db.add_all([
            models.CompanyBranding(company_id=company_id),
            models.Process(company_id=company_id, title="Removido"),
            models.Integration(company_id=company_id, name="Removida", url="https://example.com"),
            models.AutomationRun(company_id=company_id, automation_id=automation.id, trigger="manual", status="success"),
            models.AIMessage(company_id=company_id, user_id=user_id, role="user", content="Removida"),
            models.Invitation(company_id=company_id, email="invite@example.com", role="member", token_hash="invite-hash", expires_at=now),
            models.PasswordResetToken(user_id=user_id, token_hash="reset-hash", expires_at=now),
            models.PlatformAdmin(user_id=user_id),
            models.CompanyModuleConfig(company_id=company_id),
            models.EmailInboxConfig(company_id=company_id, workbook_document_id=doc.id, webhook_token="inbox-token"),
            models.EmailInboxConfig(company_id=kept_id, workbook_document_id=doc.id, webhook_token="kept-inbox-token"),
            models.AuditLog(company_id=kept_id, user_id=user_id, action="legacy.user_reference"),
            models.EmailIngestLog(company_id=company_id, document_ids=[doc.id]),
            models.CompanyAlertConfig(company_id=company_id),
            models.AlertDeliveryLog(company_id=company_id, event_type="test", channel="email", recipient="test@example.com"),
        ])
        db.commit()

    for kind in ("documents", "logos"):
        (company_dir(kept_id, kind) / "kept").write_bytes(b"kept")
        (company_dir(company_id, kind) / "removed").write_bytes(b"removed")

    r = delete_company(client, owner, company_id, "Empresa B")
    assert r.status_code == 204, r.text
    assert client.get("/api/v1/auth/me", headers=removed).status_code == 401
    assert client.get("/api/v1/auth/me", headers=kept).status_code == 200
    assert [c["name"] for c in client.get("/api/v1/platform/companies", headers=owner).json()] == ["Dona da Plataforma", "Empresa A"]
    with sessions() as db:
        assert db.get(models.Company, company_id) is None
        for table in Base.metadata.sorted_tables:
            if "company_id" in table.c:
                assert db.execute(select(table).where(table.c.company_id == company_id)).first() is None, table.name
        assert db.scalar(select(models.PasswordResetToken).where(models.PasswordResetToken.user_id == user_id)) is None
        assert db.scalar(select(models.PlatformAdmin).where(models.PlatformAdmin.user_id == user_id)) is None
        assert db.scalar(select(models.AuditLog).where(models.AuditLog.action == "platform.company_deleted"))
        assert db.scalar(select(models.AuditLog).where(models.AuditLog.action == "legacy.user_reference")).user_id is None
        assert db.scalar(select(models.EmailInboxConfig).where(models.EmailInboxConfig.company_id == kept_id)).workbook_document_id is None
    upload_dir = Path(settings.upload_dir)
    for kind in ("documents", "logos"):
        assert not (upload_dir / kind / str(company_id)).exists()
        assert (upload_dir / kind / str(kept_id) / "kept").read_bytes() == b"kept"
    assert not list(upload_dir.glob(".company-deletion-*"))

    replacement = make_client_company(client, owner, "Nova empresa", removed_user["email"])
    assert client.get("/api/v1/auth/me", headers=replacement).json()["id"] == user_id
    assert client.get("/api/v1/auth/me", headers=removed).status_code == 401


def test_company_deletion_rejects_wrong_name(client, owner, tenants):
    company_id = client.get("/api/v1/auth/me", headers=tenants[0]).json()["company_id"]
    r = delete_company(client, owner, company_id, "empresa A")
    assert r.status_code == 400 and "não corresponde" in r.json()["detail"]
    assert client.get("/api/v1/auth/me", headers=tenants[0]).status_code == 200


def test_platform_cannot_delete_own_company_or_demo(client, owner, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    demo = client.post("/api/v1/auth/demo-login").json()["user"]
    companies = client.get("/api/v1/platform/companies", headers=owner).json()
    assert {c["id"] for c in companies} == {client.get("/api/v1/auth/me", headers=owner).json()["company_id"], demo["company_id"]}
    for company in companies:
        assert company["can_delete"] is False
        r = delete_company(client, owner, company["id"], company["name"])
        assert r.status_code == 400
    assert client.get("/api/v1/platform/companies", headers=owner).json() == companies


def test_company_admin_cannot_delete_other_company(client, owner, tenants):
    company_id = client.get("/api/v1/auth/me", headers=tenants[1]).json()["company_id"]
    r = delete_company(client, tenants[0], company_id, "Empresa B")
    assert r.status_code == 403
    assert client.get("/api/v1/auth/me", headers=tenants[1]).status_code == 200


def test_duplicate_client_email(client, owner):
    r = client.post("/api/v1/platform/companies", headers=owner, json={"company_name": "Dup", "admin_name": "Dup", "admin_email": "ana@dona.com", "admin_password": PASSWORD})
    assert r.status_code == 409


def test_upgrade_from_v05_database(client):
    """Banco antigo (sem platform_admins/subscriptions) ganha administrador e assinatura ao iniciar."""
    from app.database import SessionLocal
    from app.main import upgrade_existing_data
    from app.models import Company, PlatformAdmin, User
    from app.security import hash_password
    with SessionLocal() as db:
        company = Company(name="Legada")
        company.users.append(User(name="Antigo", email="old@legada.com", password_hash=hash_password(PASSWORD), role="admin"))
        db.add(company)
        db.commit()
    upgrade_existing_data()
    with SessionLocal() as db:
        assert db.query(PlatformAdmin).count() == 1
        assert db.query(Company).one().subscription.plan == "enterprise"
