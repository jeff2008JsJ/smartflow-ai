import hashlib
import hmac
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch
from app import billing
from app.config import settings
from tests.conftest import PASSWORD, invite_user, make_client_company


def _stripe_sig(payload: bytes, secret: str, ts: int | None = None) -> str:
    t = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={t},v1={sig}"


def test_alembic_upgrade_head_creates_all_tables(tmp_path):
    db_file = tmp_path / "alembic_verify.db"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_bin = Path(sys.executable).parent / "alembic"
    env = {"PATH": str(Path(sys.executable).parent), "DATABASE_URL": f"sqlite:///{db_file}"}
    proc = subprocess.run([str(alembic_bin), "upgrade", "head"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    conn = sqlite3.connect(db_file)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    sub_cols = {r[1] for r in conn.execute("PRAGMA table_info(subscriptions)")}
    user_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    conn.close()
    assert {"companies", "users", "subscriptions", "password_reset_tokens", "invitations", "alembic_version"} <= tables
    assert {"stripe_customer_id", "stripe_subscription_id"} <= sub_cols
    assert "token_version" in user_cols


def test_invite_sends_email_when_smtp_configured(client, tenants, monkeypatch):
    a, _ = tenants
    r = client.post("/api/v1/users/invitations", headers=a, json={"email": "sem-smtp@empresa-a.com", "role": "member"})
    assert r.status_code == 201 and r.json()["email_sent"] is False

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@example.com")
    sent = []

    def fake_send(to, subject, text, html=None):
        sent.append((to, subject, text))
        return True

    with patch("app.mailer.send_email", side_effect=fake_send):
        r2 = client.post("/api/v1/users/invitations", headers=a, json={"email": "com-smtp@empresa-a.com", "role": "manager"})
    assert r2.status_code == 201 and r2.json()["email_sent"] is True
    assert len(sent) == 1 and sent[0][0] == "com-smtp@empresa-a.com" and "convite=" in sent[0][2]


def test_forgot_and_reset_password_flow(client, tenants, monkeypatch):
    a, _ = tenants
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@example.com")
    captured = {}

    def fake_send(to, user_name, reset_url):
        captured["to"] = to
        captured["url"] = reset_url
        return True

    with patch("app.auth.send_password_reset_email", side_effect=fake_send):
        r = client.post("/api/v1/auth/forgot-password", json={"email": "a@empresa-a.com"})
    assert r.status_code == 200 and r.json()["smtp_configured"] is True
    assert captured["to"] == "a@empresa-a.com"
    reset_token = captured["url"].split("redefinir=")[1]

    # Redefinir senha revoga token antigo e permite login com a nova senha
    r2 = client.post("/api/v1/auth/reset-password", json={"token": reset_token, "new_password": "nova-senha-super-segura"})
    assert r2.status_code == 204
    assert client.get("/api/v1/auth/me", headers=a).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "a@empresa-a.com", "password": "nova-senha-super-segura"}).status_code == 200
    # Token é de uso único
    assert client.post("/api/v1/auth/reset-password", json={"token": reset_token, "new_password": "outra-senha-123"}).status_code == 400


def test_stripe_checkout_portal_and_webhooks(client, owner, monkeypatch):
    c = make_client_company(client, owner, "Cliente Stripe", "stripe@cliente.com", "free")
    member = invite_user(client, c, "membro@cliente.com", "member")
    assert client.get("/api/v1/billing/status", headers=c).json()["configured"] is False
    assert client.post("/api/v1/billing/checkout", headers=c, json={"plan": "pro"}).status_code == 503
    assert client.post("/api/v1/billing/checkout", headers=member, json={"plan": "pro"}).status_code == 403

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_test_123")
    monkeypatch.setattr(settings, "stripe_price_pro", "price_pro_123")
    st = client.get("/api/v1/billing/status", headers=c).json()
    assert st["configured"] is True
    assert st["available_plans"] == ["pro"]
    assert st["has_customer"] is False
    assert st["stripe"]["configured"] is True
    assert st["asaas"]["configured"] is False

    with patch.object(billing, "stripe_post", return_value={"url": "https://checkout.stripe.com/sess_1"}) as sp:
        r = client.post("/api/v1/billing/checkout", headers=c, json={"plan": "pro"})
    assert r.status_code == 200 and r.json()["checkout_url"] == "https://checkout.stripe.com/sess_1"
    company_id = sp.call_args.args[1]["client_reference_id"]

    # Webhook com assinatura inválida falha
    bad_payload = json.dumps({"type": "checkout.session.completed", "data": {"object": {}}}).encode()
    assert client.post("/api/v1/billing/webhook", content=bad_payload, headers={"stripe-signature": "t=1,v1=bad"}).status_code == 400

    # checkout.session.completed ativa o plano Pro e vincula customer/subscription
    evt1 = json.dumps({
        "type": "checkout.session.completed",
        "data": {"object": {"client_reference_id": company_id, "customer": "cus_123", "subscription": "sub_123",
                            "metadata": {"company_id": company_id, "plan": "pro"}}},
    }).encode()
    r = client.post("/api/v1/billing/webhook", content=evt1, headers={"stripe-signature": _stripe_sig(evt1, "whsec_test_123")})
    assert r.status_code == 200
    assert client.get("/api/v1/company/subscription", headers=c).json()["plan"] == "pro"
    assert client.get("/api/v1/billing/status", headers=c).json()["has_customer"] is True

    # Portal do cliente funciona após ter customer_id
    with patch.object(billing, "stripe_post", return_value={"url": "https://billing.stripe.com/portal_1"}):
        rp = client.post("/api/v1/billing/portal", headers=c)
    assert rp.status_code == 200 and rp.json()["portal_url"] == "https://billing.stripe.com/portal_1"

    # invoice.payment_failed marca past_due
    evt2 = json.dumps({"type": "invoice.payment_failed", "data": {"object": {"id": "in_1", "customer": "cus_123"}}}).encode()
    assert client.post("/api/v1/billing/webhook", content=evt2, headers={"stripe-signature": _stripe_sig(evt2, "whsec_test_123")}).status_code == 200
    assert client.get("/api/v1/company/subscription", headers=c).json()["status"] == "past_due"

    # customer.subscription.deleted faz downgrade para free
    evt3 = json.dumps({"type": "customer.subscription.deleted", "data": {"object": {"id": "sub_123", "customer": "cus_123"}}}).encode()
    assert client.post("/api/v1/billing/webhook", content=evt3, headers={"stripe-signature": _stripe_sig(evt3, "whsec_test_123")}).status_code == 200
    sub_after = client.get("/api/v1/company/subscription", headers=c).json()
    assert sub_after["plan"] == "free" and sub_after["status"] == "active"
