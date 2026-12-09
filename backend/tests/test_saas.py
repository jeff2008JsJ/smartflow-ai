from tests.conftest import PASSWORD, invite_user, make_client_company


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
