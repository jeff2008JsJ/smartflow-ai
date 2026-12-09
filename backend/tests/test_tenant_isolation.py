"""Garante que uma empresa nunca lê, altera ou exclui dados de outra."""
from tests.conftest import invite_user


def seed(client, h):
    p = client.post("/api/v1/processes", headers=h, json={"title": "Processo A"}).json()
    i = client.post("/api/v1/integrations", headers=h, json={"name": "Hook A", "url": "https://example.com/a"}).json()
    au = client.post("/api/v1/automations", headers=h, json={"name": "Auto A", "action_type": "log", "action_config": {}}).json()
    d = client.post("/api/v1/documents", headers=h, files={"file": ("a.txt", b"segredo da empresa A", "text/plain")}).json()
    client.post(f"/api/v1/automations/{au['id']}/run", headers=h)
    return p, i, au, d


def test_lists_are_isolated(client, tenants):
    a, b = tenants
    seed(client, a)
    for path in ("/api/v1/processes", "/api/v1/integrations", "/api/v1/automations", "/api/v1/automations/runs", "/api/v1/documents"):
        assert client.get(path, headers=a).json(), path
        assert client.get(path, headers=b).json() == [], path
    assert all(u["email"].endswith("empresa-b.com") for u in client.get("/api/v1/users", headers=b).json())
    assert client.get("/api/v1/reports/summary", headers=b).json()["processes"]["total"] == 0


def test_cross_tenant_access_returns_404(client, tenants):
    a, b = tenants
    p, i, au, d = seed(client, a)
    checks = [
        ("put", f"/api/v1/processes/{p['id']}", {"json": {"title": "Hack"}}),
        ("delete", f"/api/v1/processes/{p['id']}", {}),
        ("put", f"/api/v1/integrations/{i['id']}", {"json": {"name": "Hack", "url": "https://evil.com"}}),
        ("post", f"/api/v1/integrations/{i['id']}/test", {}),
        ("delete", f"/api/v1/integrations/{i['id']}", {}),
        ("put", f"/api/v1/automations/{au['id']}", {"json": {"name": "Hack", "action_type": "log"}}),
        ("post", f"/api/v1/automations/{au['id']}/run", {}),
        ("delete", f"/api/v1/automations/{au['id']}", {}),
        ("get", f"/api/v1/documents/{d['id']}/text", {}),
        ("get", f"/api/v1/documents/{d['id']}/download", {}),
        ("delete", f"/api/v1/documents/{d['id']}", {}),
    ]
    for method, path, kw in checks:
        assert getattr(client, method)(path, headers=b, **kw).status_code == 404, path
    assert client.get(f"/api/v1/documents/{d['id']}/text", headers=a).status_code == 200


def test_cannot_reference_other_tenant_objects(client, tenants):
    a, b = tenants
    _, i, _, d = seed(client, a)
    a_user = client.get("/api/v1/users", headers=a).json()[0]
    assert client.post("/api/v1/processes", headers=b, json={"title": "X y", "owner_id": a_user["id"]}).status_code == 422
    assert client.post("/api/v1/automations", headers=b, json={"name": "X y", "action_type": "webhook", "action_config": {"integration_id": i["id"]}}).status_code == 422
    assert client.patch(f"/api/v1/users/{a_user['id']}/role", headers=b, json={"role": "member"}).status_code == 404
    assert client.delete(f"/api/v1/users/{a_user['id']}", headers=b).status_code == 404
    assert client.post("/api/v1/assistant/chat", headers=b, json={"message": "x", "document_id": d["id"]}).status_code in (404, 503)


def test_company_admin_is_not_platform_admin(client, tenants):
    a, _ = tenants
    assert client.get("/api/v1/platform/companies", headers=a).status_code == 403
    assert client.put("/api/v1/platform/companies/1/subscription", headers=a, json={"plan": "enterprise", "status": "active"}).status_code == 403
