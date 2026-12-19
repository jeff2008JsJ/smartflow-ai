import json
from datetime import datetime, timedelta, timezone

import pytest

from app import diagnostics
from app.database import SessionLocal
from app.models import AlertDeliveryLog, EmailIngestLog
from app.plans import PLANS, usage
from tests.conftest import auth, invite_user


@pytest.mark.parametrize("mode", ["ai", "disabled", "provider_error"])
def test_diagnostics_are_admin_only_tenant_scoped_and_use_safe_facts(client, tenants, monkeypatch, mode):
    first, second = tenants
    first_id, second_id = [client.get("/api/v1/auth/me", headers=h).json()["company_id"] for h in tenants]
    member = invite_user(client, first, "member@example.com", "member")
    with SessionLocal() as db:
        db.add_all([
            EmailIngestLog(company_id=first_id, status="no_attachments", detail="private-first-log"),
            AlertDeliveryLog(company_id=second_id, status="failed", event_type="test", channel="email", detail="private-second-log",
                             created_at=datetime.now(timezone.utc) - timedelta(days=8)),
            AlertDeliveryLog(company_id=second_id, status="failed", event_type="test", channel="email", detail="private-other-company-log"),
        ])
        db.commit()

    calls = []

    def model(system, messages):
        assert "português do Brasil" in system
        calls.append(messages[0]["content"])
        if mode == "provider_error":
            raise diagnostics.ProviderError("private-provider-error")
        return "Confira o histórico de importação em Configurações."

    monkeypatch.setattr(diagnostics, "call_model", model)
    monkeypatch.setattr(diagnostics.settings, "model_api_key", "private-key", raising=True)
    monkeypatch.setattr(type(diagnostics.settings), "assistant_configured", mode != "disabled")
    request = {"problem": "O Outlook não importou o arquivo. private-user-description"}
    assert client.post("/api/v1/diagnostics", json=request).status_code == 401
    assert client.post("/api/v1/diagnostics", headers=member, json=request).status_code == 403
    result = client.post("/api/v1/diagnostics", headers=first, json=request)
    other = client.post("/api/v1/diagnostics", headers=second, json=request)
    assert result.status_code == other.status_code == 200
    body = result.json()
    assert body["mode"] == ("ai" if mode == "ai" else "basic")
    assert bool(body["answer"]) == (mode == "ai")
    first_checks = {check["id"]: check for check in body["checks"]}
    other_checks = {check["id"]: check for check in other.json()["checks"]}
    assert set(first_checks) == {"smtp", "fiscal", "ai", "uploads", "errors", "services"}
    assert body["checks"][0]["id"] == "errors"
    assert "Importações sem anexo aceito: 1. Alertas com falha: 0." in first_checks["errors"]["detail"]
    assert "Importações sem anexo aceito: 0. Alertas com falha: 1." in other_checks["errors"]["detail"]
    assert all(check["next_step"] for check in body["checks"])
    assert "private-" not in result.text and "private-" not in other.text
    if mode != "disabled":
        assert len(calls) == 2
        assert "errors" in json.loads(calls[0])["topicos"]
        assert all("private-" not in call for call in calls)
    else:
        assert not calls


def test_demo_diagnostics_consume_the_chat_quota_without_storing_history(client, owner, monkeypatch):
    demo = client.post("/api/v1/auth/demo-login").json()
    assert demo["user"]["role"] == "admin" and demo["user"]["is_demo"]
    headers = auth(demo["access_token"])
    monkeypatch.setitem(PLANS["pro"]["limits"], "ai_messages_month", 1)
    monkeypatch.setattr(type(diagnostics.settings), "assistant_configured", True)
    calls = []

    def model(*args):
        calls.append(args)
        raise diagnostics.ProviderError("unavailable")

    monkeypatch.setattr(diagnostics, "call_model", model)
    assert client.post("/api/v1/diagnostics", headers=headers, json={}).json()["mode"] == "basic"
    assert client.post("/api/v1/diagnostics", headers=headers, json={}).status_code == 402
    assert len(calls) == 1
    assert client.get("/api/v1/assistant/history", headers=headers).json() == []
    with SessionLocal() as db:
        assert usage(db, demo["user"]["company_id"])["ai_messages_month"] == 1
