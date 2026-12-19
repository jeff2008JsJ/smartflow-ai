from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import AIMessage, CarrierPickup, Document, EmailInboxConfig, NfeEmailReply, NfeValidation, PickupEvent, User
from app.plans import usage
from tests.conftest import invite_user
from tests.test_nfe_replies_and_pickups import carrier, enable, pickup, validate


@pytest.mark.parametrize("module", ["assistant", "documents", "processes", "nfe/validations", "pickups"])
def test_delete_item_and_clear_company_history(client, owner, tenants, module):
    a, b = tenants
    member = invite_user(client, a, "member@example.com", "member")
    if module in ("nfe/validations", "pickups"):
        enable(client, owner, "Empresa A")
        enable(client, owner, "Empresa B")
    route = f"/api/v1/{module}"
    history = f"{route}/company-history" if module == "assistant" else f"{route}/history"
    listing = f"{route}/history" if module == "assistant" else route
    item_base = listing

    def create(headers, email):
        if module == "documents":
            res = client.post(route, headers=headers, files={"file": ("exemplo.txt", b"documento", "text/plain")})
            assert res.status_code == 201, res.text
            doc_id = res.json()["id"]
            with SessionLocal() as db:
                row = db.get(Document, doc_id)
                path = Path(settings.upload_dir) / "documents" / str(row.company_id) / row.stored_name
            return doc_id, path
        if module == "processes":
            res = client.post(route, headers=headers, json={"title": "Processo exemplo"})
            assert res.status_code == 201, res.text
            return res.json()["id"], None
        if module == "assistant":
            with SessionLocal() as db:
                user = db.scalar(select(User).where(User.email == email))
                row = AIMessage(company_id=user.company_id, user_id=user.id, role="user", content="Exemplo")
                db.add(row)
                db.commit()
                return row.id, None
        if module == "nfe/validations":
            validation_id = validate(client, headers)["validation_id"]
            with SessionLocal() as db:
                row = db.get(NfeValidation, validation_id)
                db.add(NfeEmailReply(company_id=row.company_id, validation_id=row.id, action="approval",
                                     recipients=[], subject="Teste", body="Teste", delivery="smtp"))
                db.commit()
            return validation_id, None
        carrier_id = carrier(client, headers)
        pickup_id = pickup(client, headers, carrier_id)["id"]
        res = client.post(f"{route}/{pickup_id}/proofs", headers=headers,
                          files={"file": ("comprovante.png", b"comprovante", "image/png")})
        assert res.status_code == 201, res.text
        with SessionLocal() as db:
            row = db.get(PickupEvent, res.json()["id"])
            path = Path(settings.upload_dir) / "pickup_proofs" / str(row.company_id) / row.stored_name
        return pickup_id, path

    first, first_file = create(member, "member@example.com")
    second, second_file = create(member, "member@example.com")
    other, other_file = create(b, "b@empresa-b.com")
    for path in (first_file, second_file, other_file):
        if path:
            assert path.is_file()
    assert client.delete(f"{item_base}/{other}", headers=member).status_code == 404
    assert client.delete(history, headers=member).status_code == 403
    if module == "assistant":
        assert client.delete(f"{item_base}/{first}", headers=a).status_code == 404
    response = client.delete(f"{item_base}/{first}", headers=member)
    assert response.status_code == 204, response.text
    assert first not in {row["id"] for row in client.get(listing, headers=member).json()}
    assert second in {row["id"] for row in client.get(listing, headers=member).json()}
    response = client.delete(history, headers=a)
    assert response.status_code == 204, response.text
    assert client.get(listing, headers=member).json() == []
    assert [row["id"] for row in client.get(listing, headers=b).json()] == [other]
    for path in (first_file, second_file):
        if path:
            assert not path.exists()
    if other_file:
        assert other_file.is_file()
    with SessionLocal() as db:
        if module == "assistant":
            consumed = [db.get(AIMessage, mid) for mid in (first, second)]
            assert all(row.user_id is None and row.content == "" and row.provider == "" for row in consumed)
            assert usage(db, consumed[0].company_id)["ai_messages_month"] == 2
        if module == "nfe/validations":
            assert list(db.scalars(select(NfeEmailReply.validation_id))) == [other]
        if module == "pickups":
            assert set(db.scalars(select(PickupEvent.pickup_id))) == {other}
            assert db.get(CarrierPickup, other) is not None
            assert len(client.get(f"{route}/carriers", headers=a).json()) == 2


def test_legacy_assistant_cleanup_is_personal_even_for_admin(client, tenants):
    admin, _ = tenants
    member = invite_user(client, admin, "member@example.com", "member")
    with SessionLocal() as db:
        users = db.scalars(select(User).where(User.email.in_(("a@empresa-a.com", "member@example.com")))).all()
        for user in users:
            db.add(AIMessage(company_id=user.company_id, user_id=user.id, role="user", content=user.email))
        db.commit()
        company_id = users[0].company_id

    route = "/api/v1/assistant/history"
    assert client.delete(route, headers=admin).status_code == 204
    assert client.get(route, headers=admin).json() == []
    assert [row["content"] for row in client.get(route, headers=member).json()] == ["member@example.com"]
    assert client.delete(route, headers=member).status_code == 204
    assert client.get(route, headers=member).json() == []
    with SessionLocal() as db:
        assert usage(db, company_id)["ai_messages_month"] == 2


def test_company_assistant_cleanup_erases_departed_users_messages(client, tenants):
    admin, _ = tenants
    with SessionLocal() as db:
        company_id = db.scalar(select(User.company_id).where(User.email == "a@empresa-a.com"))
        question = AIMessage(company_id=company_id, role="user", content="Pergunta antiga", provider="example")
        reply = AIMessage(company_id=company_id, role="assistant", content="Resposta antiga", provider="example")
        db.add_all([question, reply])
        db.commit()
        question_id, reply_id = question.id, reply.id

    for _ in range(2):
        assert client.delete("/api/v1/assistant/company-history", headers=admin).status_code == 204
        with SessionLocal() as db:
            question = db.get(AIMessage, question_id)
            assert (question.user_id, question.content, question.provider) == (None, "", "")
            assert db.get(AIMessage, reply_id) is None
            assert usage(db, company_id)["ai_messages_month"] == 1


def test_carrier_delete_detaches_own_pickups_without_deleting_them(client, owner, tenants):
    a, b = tenants
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    own, other = carrier(client, a), carrier(client, b)
    own_pickup = pickup(client, a, own)
    pickup_id = own_pickup["id"]
    route = "/api/v1/pickups"
    path = f"{route}/{pickup_id}"
    links = client.get(f"{path}/links", headers=a).json()
    assert links["carrier_token"]
    assert client.delete(f"{route}/carriers/{other}", headers=a).status_code == 404
    assert client.delete(f"{route}/carriers/{own}", headers=a).status_code == 204
    assert client.get(f"{route}/carriers", headers=a).json() == []
    assert [row["id"] for row in client.get(f"{route}/carriers", headers=b).json()] == [other]
    assert [(row["id"], row["carrier_id"]) for row in client.get(route, headers=a).json()] == [(pickup_id, None)]
    assert client.get(f"{path}/links", headers=a).json() == {**links, "carrier_token": None}
    assert client.post("/api/v1/public/pickups/carrier", json={"token": links["carrier_token"]}).status_code == 404
    assert client.post("/api/v1/public/pickups/track", json={"token": links["tracking_token"]}).status_code == 200
    response = client.put(path, headers=a, json={**own_pickup, "carrier_id": None, "status": "delivered", "notes": "Entregue"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "delivered"
    assert response.json()["notes"] == "Entregue"


def test_nfe_pickup_draft_requires_carrier_before_request(client, owner, tenants):
    admin, _ = tenants
    enable(client, owner, "Empresa A")
    validation_id = validate(client, admin)["validation_id"]
    route = "/api/v1/pickups"
    result = client.post(f"{route}/from-nfe/{validation_id}", headers=admin)
    assert result.status_code == 201, result.text
    draft = result.json()
    assert draft["status"] == "draft" and draft["carrier_id"] is None
    path = f"{route}/{draft['id']}"
    request = {**draft, "status": "requested", "expected_on": date.today().isoformat()}
    assert client.put(path, headers=admin, json=request).status_code == 422
    carrier_id = carrier(client, admin)
    result = client.put(path, headers=admin, json={**request, "carrier_id": carrier_id})
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "requested"


def test_document_cleanup_preserves_configured_workbook_and_validation_xml(client, owner, tenants):
    admin, _ = tenants
    enable(client, owner, "Empresa A")
    validation_id = validate(client, admin)["validation_id"]
    with SessionLocal() as db:
        validation = db.get(NfeValidation, validation_id)
        xml_id = validation.document_id
        company_id = validation.company_id
    route = "/api/v1/documents"
    workbook = client.post(route, headers=admin,
                           files={"file": ("controle.xlsx", b"arquivo de exemplo", "application/octet-stream")})
    assert workbook.status_code == 201, workbook.text
    workbook_id = workbook.json()["id"]
    with SessionLocal() as db:
        db.add(EmailInboxConfig(company_id=company_id, workbook_document_id=workbook_id, webhook_token="test-inbox"))
        db.commit()

    unused = client.post(route, headers=admin, files={"file": ("rascunho.xml", b"<test/>", "application/xml")})
    assert unused.status_code == 201, unused.text
    assert client.delete(f"{route}/{workbook_id}", headers=admin).status_code == 409
    cleanup = client.delete(f"{route}/history", headers=admin)
    assert cleanup.status_code == 204, cleanup.text
    assert {row["id"] for row in client.get(route, headers=admin).json()} == {workbook_id, xml_id}
    for doc_id in (workbook_id, xml_id):
        assert client.get(f"{route}/{doc_id}/download", headers=admin).status_code == 200
    with SessionLocal() as db:
        assert db.get(NfeValidation, validation_id).document_id == xml_id
        assert db.scalar(select(EmailInboxConfig).where(EmailInboxConfig.company_id == company_id)).workbook_document_id == workbook_id
