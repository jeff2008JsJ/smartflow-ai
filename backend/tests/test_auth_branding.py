from tests.conftest import PASSWORD, auth, invite_user


def test_bootstrap_only_once(client, owner):
    r = client.post("/api/v1/auth/register-company", json={"company_name": "Outra", "name": "Xx", "email": "x@x.com", "password": PASSWORD})
    assert r.status_code == 403
    assert client.get("/api/v1/auth/bootstrap-status").json() == {"needs_setup": False}
    me = client.get("/api/v1/auth/me", headers=owner).json()
    assert me["is_platform_admin"] and me["role"] == "admin"


def test_login_errors_and_rate_limit(client, owner):
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"email": "ana@dona.com", "password": "errada"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "ana@dona.com", "password": PASSWORD}).status_code == 429


def test_invalid_token(client):
    assert client.get("/api/v1/auth/me", headers=auth("abc")).status_code == 401
    assert client.get("/api/v1/processes").status_code == 401


def test_branding_persists_and_logo_upload(client, tenants):
    a, b = tenants
    assert client.get("/api/v1/company/branding", headers=a).json()["brand_name"] == "SmartFlow AI"
    r = client.put("/api/v1/company/branding", headers=a, json={"brand_name": "Acme Flow", "logo_url": "", "primary_color": "#112233", "accent_color": "#445566"})
    assert r.status_code == 200
    assert client.get("/api/v1/company/branding", headers=a).json()["primary_color"] == "#112233"
    assert client.get("/api/v1/company/branding", headers=b).json()["brand_name"] == "SmartFlow AI"
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = client.post("/api/v1/company/branding/logo", headers=a, files={"file": ("logo.png", png, "image/png")})
    assert r.status_code == 200
    url = r.json()["logo_url"]
    assert client.get(url).content == png
    assert client.post("/api/v1/company/branding/logo", headers=a, files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    r = client.put("/api/v1/company/branding", headers=a, json={"brand_name": "X Y", "logo_url": "javascript:alert(1)", "primary_color": "#112233", "accent_color": "#445566"})
    assert r.status_code == 422


def test_member_cannot_edit_branding_or_users(client, tenants):
    a, _ = tenants
    member = invite_user(client, a, "m@empresa-a.com", "member")
    body = {"brand_name": "Hack", "logo_url": "", "primary_color": "#000000", "accent_color": "#000000"}
    assert client.put("/api/v1/company/branding", headers=member, json=body).status_code == 403
    assert client.post("/api/v1/users/invitations", headers=member, json={"email": "z@z.com", "role": "admin"}).status_code == 403
    assert client.get("/api/v1/platform/companies", headers=member).status_code == 403


def test_invites_roles_and_last_admin(client, tenants):
    a, _ = tenants
    invite_user(client, a, "g@empresa-a.com", "manager")
    users = client.get("/api/v1/users", headers=a).json()
    assert {u["role"] for u in users} == {"admin", "manager"}
    me = client.get("/api/v1/auth/me", headers=a).json()
    assert client.patch(f"/api/v1/users/{me['id']}/role", headers=a, json={"role": "member"}).status_code == 400
    assert client.delete(f"/api/v1/users/{me['id']}", headers=a).status_code == 400
    r = client.post("/api/v1/users/invitations", headers=a, json={"email": "g@empresa-a.com", "role": "member"})
    assert r.status_code == 409


def test_invite_single_use(client, tenants):
    a, _ = tenants
    r = client.post("/api/v1/users/invitations", headers=a, json={"email": "u@empresa-a.com", "role": "member"})
    token = r.json()["invite_url"].split("convite=")[1]
    assert client.get(f"/api/v1/auth/invite/{token}").json()["company_name"] == "Empresa A"
    body = {"token": token, "name": "Uma Pessoa", "password": PASSWORD}
    assert client.post("/api/v1/auth/accept-invite", json=body).status_code == 201
    assert client.post("/api/v1/auth/accept-invite", json=body).status_code == 400


def test_change_password(client, tenants):
    a, _ = tenants
    assert client.post("/api/v1/auth/change-password", headers=a, json={"current_password": "errada", "new_password": "nova-senha-123"}).status_code == 400
    r = client.post("/api/v1/auth/change-password", headers=a, json={"current_password": PASSWORD, "new_password": "nova-senha-123"})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/me", headers=a).status_code == 401
    new_headers = auth(r.json()["access_token"])
    assert client.get("/api/v1/auth/me", headers=new_headers).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "a@empresa-a.com", "password": "nova-senha-123"}).status_code == 200


def test_logout_revokes_token(client, tenants):
    a, _ = tenants
    assert client.post("/api/v1/auth/logout", headers=a).status_code == 204
    assert client.get("/api/v1/auth/me", headers=a).status_code == 401


def test_logo_replacement_deletes_old_file(client, tenants):
    a, _ = tenants
    png1 = b"\x89PNG\r\n\x1a\n" + b"1" * 100
    png2 = b"\x89PNG\r\n\x1a\n" + b"2" * 100
    url1 = client.post("/api/v1/company/branding/logo", headers=a, files={"file": ("logo1.png", png1, "image/png")}).json()["logo_url"]
    assert client.get(url1).status_code == 200
    url2 = client.post("/api/v1/company/branding/logo", headers=a, files={"file": ("logo2.png", png2, "image/png")}).json()["logo_url"]
    assert url1 != url2
    assert client.get(url1).status_code == 404
    assert client.get(url2).content == png2
    r = client.put("/api/v1/company/branding", headers=a, json={"brand_name": "Acme", "logo_url": "", "primary_color": "#112233", "accent_color": "#445566"})
    assert r.status_code == 200
    assert client.get(url2).status_code == 404


def test_ratelimit_prunes_expired_keys():
    from app.ratelimit import FailureLimiter
    limiter = FailureLimiter(max_failures=2, window_seconds=0, max_keys=1)
    limiter.fail("ip1:a@a.com")
    assert not limiter.blocked("ip1:a@a.com")
    assert "ip1:a@a.com" not in limiter._hits
