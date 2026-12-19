import io
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app import alerts, mailer, nfe_replies, pickups
from app.config import settings
from app.database import SessionLocal
from app.demo import DEMO_XML_VALID
from app.models import CompanyAlertConfig, CompanyModuleConfig, NfeValidation, User, utcnow

NFE = "/api/v1/nfe"
PICKUPS = "/api/v1/pickups"
PUBLIC = "/api/v1/public/pickups"


def enable(client, owner, company):
    row = next(c for c in client.get("/api/v1/platform/companies", headers=owner).json() if c["name"] == company)
    response = client.put(f"/api/v1/platform/companies/{row['id']}/modules", headers=owner,
                          json={"enabled_modules": {"nfe_validator": True, "carrier_pickups": True}})
    assert response.status_code == 200


def validate(client, headers, *, xml=DEMO_XML_VALID, **overrides):
    doc = client.post("/api/v1/documents", headers=headers,
                      files={"file": ("exemplo.xml", xml.encode(), "application/xml")})
    assert doc.status_code == 201, doc.text
    result = client.post(f"{NFE}/validate", headers=headers, json={"nfe_document_id": doc.json()["id"], **overrides})
    assert result.status_code == 200, result.text
    return result.json()


def carrier(client, headers):
    result = client.post(f"{PICKUPS}/carriers", headers=headers,
                         json={"name": "Transportadora Exemplo", "email": "coletas@carrier.example.com"})
    assert result.status_code == 201, result.text
    return result.json()["id"]


def pickup(client, headers, carrier_id, **overrides):
    yesterday = date.today() - timedelta(days=1)
    data = {"carrier_id": carrier_id, "reference": "Pedido fictício 12", "protocol": "", "origin": "Origem interna",
            "requested_on": (yesterday - timedelta(days=1)).isoformat(), "expected_on": yesterday.isoformat(), **overrides}
    result = client.post(PICKUPS, headers=headers, json=data)
    assert result.status_code == 201, result.text
    return result.json()


def test_authorized_xml_exposes_sefaz_protocol_and_cannot_send_emission_email(client, owner, tenants, monkeypatch):
    a, _ = tenants
    enable(client, owner, "Empresa A")
    send = MagicMock(return_value=True)
    monkeypatch.setattr(nfe_replies, "send_email", send)
    stamp = "2026-12-10T10:16:00-03:00"
    protocol = (
        "<protNFe><infProt><chNFe>35261222333444000181550010000004381000004381</chNFe>"
        f"<dhRecbto>{stamp}</dhRecbto><nProt>135260000000001</nProt><cStat>100</cStat></infProt></protNFe>"
    )
    xml = DEMO_XML_VALID.replace("</nfeProc>", protocol + "</nfeProc>")
    data = validate(client, a, xml=xml)
    assert data["decision"] == "LIBERAR"
    expected = {"number": "135260000000001", "received_at": stamp, "environment": "production"}
    assert data["summary"]["sefaz_protocol"] == expected
    assert "já foi emitida" in data["sta_message"]
    route = f"{NFE}/validations/{data['validation_id']}"
    assert client.get(route, headers=a).json()["summary"]["sefaz_protocol"] == expected
    assert client.get(route + "/reply/approval/preview", headers=a).status_code == 409
    assert client.post(route + "/reply/approval", headers=a).status_code == 409
    send.assert_not_called()

    rejected = validate(client, a, xml=xml.replace("<cStat>100</cStat>", "<cStat>301</cStat>"))
    assert rejected["summary"]["sefaz_protocol"] is None
    preview = client.get(f"{NFE}/validations/{rejected['validation_id']}/reply/approval/preview", headers=a)
    assert preview.status_code == 200
    assert "Você pode emitir a nota fiscal na SEFAZ" in preview.json()["text_body"]
    assert "<li>Responda a este e-mail com o DANFE em PDF e o XML autorizado.</li>" in preview.json()["html_body"]
    send.assert_not_called()

    assert client.put("/api/v1/company/modules", headers=a, json={"nfe_config": {
        "reply_recipients": "fiscal@example.com",
    }}).status_code == 200
    test_xml = xml.replace("<infProt>", "<infProt><tpAmb>2</tpAmb>")
    homologation = validate(client, a, xml=test_xml)
    assert homologation["summary"]["sefaz_protocol"] == {**expected, "environment": "homologation"}
    assert "liberada para emissão" in homologation["sta_message"]
    route = f"{NFE}/validations/{homologation['validation_id']}/reply/approval"
    assert client.get(route + "/preview", headers=a).status_code == 200
    assert client.post(route, headers=a).json()["reply_status"] == "released"
    send.assert_called_once()


@pytest.mark.parametrize("open_first", ["detail", "approval"])
def test_legacy_validation_keeps_recovered_protocol_after_xml_is_deleted(client, owner, tenants, open_first):
    a, _ = tenants
    enable(client, owner, "Empresa A")
    xml = DEMO_XML_VALID.replace("</nfeProc>", "<protNFe><infProt><tpAmb>1</tpAmb><cStat>100</cStat>"
                                "<nProt>135260000000001</nProt></infProt></protNFe></nfeProc>")
    validation_id = validate(client, a, xml=xml)["validation_id"]
    with SessionLocal() as db:
        row = db.get(NfeValidation, validation_id)
        document_id = row.document_id
        row.result = {**row.result, "summary": {key: value for key, value in row.result["summary"].items()
                                                if key != "sefaz_protocol"}}
        db.commit()

    route = f"{NFE}/validations/{validation_id}"
    approval = route + "/reply/approval"
    if open_first == "detail":
        assert client.get(route, headers=a).json()["summary"]["sefaz_protocol"]["number"] == "135260000000001"
    else:
        assert client.post(approval, headers=a).status_code == 409
    assert client.delete(f"/api/v1/documents/{document_id}", headers=a).status_code == 204
    assert client.get(route, headers=a).json()["summary"]["sefaz_protocol"]["environment"] == "production"
    assert client.post(approval, headers=a).status_code == 409


def test_pickup_email_uses_selected_company_carrier_and_logistics_from_xml(client, owner, tenants, monkeypatch):
    a, b = tenants
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    match = client.post(f"{PICKUPS}/carriers", headers=a, json={
        "name": "Transportadora Padrão", "cnpj": "33.444.555/0001-81", "email": "padrao@carrier.example.com",
    }).json()
    selected = client.post(f"{PICKUPS}/carriers", headers=a, json={
        "name": "Transportadora Alternativa", "contact": "Equipe de Coletas",
        "email": "coletas@carrier.example.com,agenda@carrier.example.com",
    }).json()
    foreign = carrier(client, b)
    xml = DEMO_XML_VALID.replace("</dest>", "</dest><retirada><xLgr>Rua Fictícia</xLgr><nro>10</nro>"
                                "<xMun>Cidade Exemplo</xMun><UF>SP</UF><fone>11900000000</fone></retirada>"
                                "<entrega><xLgr>Avenida de Teste</xLgr><nro>20</nro></entrega>")
    xml = xml.replace("</transp>", "<vol><qVol>1</qVol><pesoB>2.500</pesoB><pesoL>2</pesoL></vol></transp>")
    data = validate(client, a, xml=xml)
    route = f"{PICKUPS}/from-nfe/{data['validation_id']}"
    options = client.get(route + "/email-carriers", headers=a).json()
    assert {row["id"] for row in options["carriers"]} == {match["id"], selected["id"]}
    assert options["default_carrier_id"] == match["id"]
    assert client.get(f"{route}/email/{foreign}/preview", headers=a).status_code == 404
    assert client.post(f"{route}/email/{selected['id']}", headers=b).status_code == 404

    assert client.put("/api/v1/company/modules", headers=a, json={"nfe_config": {
        "pickup_subject": "{carrier} | Coleta da NF {nf_number}",
    }}).status_code == 200
    email = f"{route}/email/{selected['id']}"
    preview = client.get(email + "/preview", headers=a).json()
    assert preview["subject"] == "Transportadora Alternativa | Coleta da NF 000438"
    for fragment in ("Equipe de Coletas", "Rua Fictícia, 10", "Cidade Exemplo/SP", "Avenida de Teste, 20",
                     "11900000000", "Volumes: 3", "Peso bruto: 22,5 kg"):
        assert fragment in preview["text_body"]
        assert fragment in preview["html_body"]
    assert "<li>Remetente:" in preview["html_body"]
    assert preview["mailto"].startswith("mailto:coletas@carrier.example.com,agenda@carrier.example.com?")

    send = MagicMock(return_value=True)
    monkeypatch.setattr(nfe_replies, "send_email", send)
    assert client.post(email, headers=a).json() == {"delivery": "sent", "mailto": None}
    assert [call.args[0] for call in send.call_args_list] == ["coletas@carrier.example.com", "agenda@carrier.example.com"]
    assert all(call.args[1:] == (preview["subject"], preview["text_body"], preview["html_body"])
               for call in send.call_args_list)


@pytest.mark.parametrize("configured", [True, False])
def test_approval_and_pickup_smtp_use_company_reply_to_or_sender_email(client, owner, tenants, monkeypatch, configured):
    a, b = tenants
    enable(client, owner, "Empresa A")
    modules = "/api/v1/company/modules"
    reply_to = "fiscal@example.com" if configured else ""
    cfg = {"reply_to": reply_to, "reply_recipients": "issuer@example.com"}
    assert client.put(modules, headers=a, json={"nfe_config": cfg}).status_code == 200
    assert client.put(modules, headers=a, json={"nfe_config": {
        "reply_to": "fiscal@example.com, invalid@example.com",
    }}).status_code == 422
    assert client.get(modules, headers=a).json()["nfe_config"]["reply_to"] == reply_to
    assert client.get(modules, headers=b).json()["nfe_config"]["reply_to"] == ""

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_from", "no-reply@example.com")
    smtp = MagicMock()
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)
    validation_id = validate(client, a)["validation_id"]
    carrier_id = carrier(client, a)
    issuer = client.post(f"{NFE}/validations/{validation_id}/reply/approval", headers=a)
    pickup_response = client.post(f"{PICKUPS}/from-nfe/{validation_id}/email/{carrier_id}", headers=a)
    assert issuer.json()["reply"]["delivery"] == pickup_response.json()["delivery"] == "sent"
    sends = smtp.return_value.__enter__.return_value.send_message.call_args_list
    assert len(sends) == 2
    for call in sends:
        assert call.args[0]["From"] == "no-reply@example.com"
        assert call.args[0]["Reply-To"] == (reply_to or "a@empresa-a.com")


def test_stored_legacy_approval_templates_use_new_defaults_without_changing_custom_values(client, owner, tenants):
    a, b = tenants
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    legacy_subject = "Emissão autorizada — NF-e {nf_number}"
    legacy_body = "Olá, {partner},\n\nA NF-e {nf_number} foi conferida. A emissão na SEFAZ está autorizada.\n\nObrigado,\n{company}"
    with SessionLocal() as db:
        config_a = db.scalar(select(CompanyModuleConfig).join(User, User.company_id == CompanyModuleConfig.company_id)
                             .where(User.email == "a@empresa-a.com"))
        config_b = db.scalar(select(CompanyModuleConfig).join(User, User.company_id == CompanyModuleConfig.company_id)
                             .where(User.email == "b@empresa-b.com"))
        config_a.nfe_config = {**config_a.nfe_config, "approval_subject": legacy_subject, "approval_body": legacy_body}
        config_b.nfe_config = {**config_b.nfe_config, "approval_subject": "Equipe Fiscal | " + legacy_subject,
                               "approval_body": legacy_body + "\nEquipe Fiscal"}
        company_a = config_a.company_id
        db.commit()

    for headers, expected_subject, expected_text in [
        (a, "Autorização para emitir na SEFAZ — NF-e 000438", "Responda a este e-mail com o DANFE em PDF"),
        (b, "Equipe Fiscal | Emissão autorizada — NF-e 000438", "Obrigado,\nEmpresa B\nEquipe Fiscal"),
    ]:
        validation_id = validate(client, headers)["validation_id"]
        response = client.get(f"{NFE}/validations/{validation_id}/reply/approval/preview", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["subject"] == expected_subject
        assert expected_text in response.json()["text_body"]

    with SessionLocal() as db:
        config = db.get(CompanyModuleConfig, company_a).nfe_config
        assert config["approval_subject"] == legacy_subject
        assert config["approval_body"] == legacy_body


def test_nfe_replies_use_saved_result_and_tenant_templates(client, owner, tenants, monkeypatch):
    a, b = tenants
    assert client.get(f"{NFE}/validations", headers=a).status_code == 403
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    cfg = {"reply_recipients": "fiscal@issuer.example.com; expedicao@issuer.example.com",
           "correction_body": "Corrija a NF-e {nf_number}, por favor.",
           "approval_subject": "Aprovada {nf_number} por {company}"}
    assert client.put("/api/v1/company/modules", headers=a, json={"nfe_config": cfg}).status_code == 200
    assert client.get("/api/v1/company/modules", headers=b).json()["nfe_config"]["reply_recipients"] == ""
    good = validate(client, a)
    bad = validate(client, a, expected_recipient_cnpj="11222333000100")
    assert good["decision"] == "LIBERAR", good["checks"]
    assert bad["errors_count"] > 0
    good_route = f"{NFE}/validations/{good['validation_id']}"
    bad_route = f"{NFE}/validations/{bad['validation_id']}"
    assert client.post(f"{good_route}/reply/approval", headers=b).status_code == 404
    assert client.post(f"{bad_route}/reply/approval", headers=a).status_code == 409
    calls = []
    monkeypatch.setattr(nfe_replies, "send_email", lambda *args: calls.append(args) or False)
    monkeypatch.setattr(settings, "smtp_host", "")
    fallback = client.post(f"{bad_route}/reply/correction", headers=a).json()
    assert fallback["reply_status"] == "pending"
    assert fallback["reply"]["delivery"] == "manual"
    assert fallback["mailto"].startswith("mailto:fiscal@issuer.example.com,expedicao@issuer.example.com?")
    assert "Corrija a NF-e" in calls[0][2]
    assert any(check["message"] in calls[0][2] for check in bad["checks"] if check["status"] == "error")
    monkeypatch.setattr(nfe_replies, "send_email", lambda *args, **kwargs: calls.append(args) or True)
    assert client.post(f"{bad_route}/reply/correction", headers=a).json()["reply_status"] == "correction_sent"
    approved = client.post(f"{good_route}/reply/approval", headers=a).json()
    assert approved["reply_status"] == "released"
    assert calls[-1][1].startswith("Aprovada 000438 por Empresa A")
    assert client.post(f"{good_route}/reply/approval", headers=a).status_code == 409
    history = client.get(bad_route, headers=a).json()["replies"]
    assert [row["delivery"] for row in history] == ["sent", "manual"]
    assert all(row["created_at"] for row in history)


def test_correction_preview_matches_smtp_and_can_be_copied_without_recipients(client, owner, tenants, monkeypatch):
    a, b = tenants
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    modules = "/api/v1/company/modules"
    cfg = {"correction_body": "Olá, <parceiro>\n\n{divergences}\n\nAté logo.",
           "correction_guidelines": "- Envie o XML\n• Informe o pedido <123>",
           "email_signature": "Equipe Fiscal & Logística\nEmpresa A"}
    saved = client.put(modules, headers=a, json={"nfe_config": cfg}).json()["nfe_config"]
    assert all(saved[key] == value for key, value in cfg.items())
    other = client.get(modules, headers=b).json()["nfe_config"]
    assert other["correction_guidelines"] == other["email_signature"] == ""
    bad = validate(client, a, expected_recipient_cnpj="11222333000100")
    validation = f"{NFE}/validations/{bad['validation_id']}"
    route = validation + "/reply/correction"
    preview = route + "/preview"
    assert client.get(preview, headers=b).status_code == 404
    assert client.get(validation + "/reply/approval/preview", headers=a).status_code == 409
    response = client.get(preview, headers=a)
    assert response.status_code == 200, response.text
    message = response.json()
    assert message["requires_reissue_notice"] is False
    assert message["divergence_count"] == bad["errors_count"] == 1
    for label in ("#", "Item / Campo", "Como está na NF", "Correção solicitada"):
        assert f">{label}</th>" in message["html_body"]
    for body in (message["html_body"], message["text_body"]):
        assert "NF-e nº 000438" in body
        assert "Arquivo: exemplo.xml" in body
        assert "Divergências: 1" in body
        assert "CNPJ Destinatário" in body
        assert "Ajuste SINIEF" not in body
    assert message["html_body"].count("<table ") == 1
    assert "Olá, &lt;parceiro&gt;" in message["html_body"]
    assert "<li>Informe o pedido &lt;123&gt;</li>" in message["html_body"]
    assert "Equipe Fiscal &amp; Logística<br>Empresa A" in message["html_body"]
    assert "Orientações para correção\n• Envie o XML\n• Informe o pedido <123>" in message["text_body"]
    assert "Equipe Fiscal & Logística\nEmpresa A" in message["text_body"]
    assert client.get(validation, headers=a).json()["replies"] == []
    assert client.post(route, headers=a).status_code == 422

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@example.com")
    smtp = MagicMock()
    monkeypatch.setattr(mailer.smtplib, "SMTP", smtp)
    client.put(modules, headers=a, json={"nfe_config": {"reply_recipients": "fiscal@example.com"}})
    sent = client.post(route, headers=a)
    assert sent.status_code == 200 and sent.json()["reply"]["delivery"] == "sent"
    mime = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert mime.get_content_type() == "multipart/alternative"
    assert mime["Subject"] == message["subject"]
    assert mime.get_body(("plain",)).get_content().rstrip("\n") == message["text_body"]
    assert mime.get_body(("html",)).get_content().rstrip("\n") == message["html_body"]

    cleared = {"correction_guidelines": "", "email_signature": ""}
    assert client.put(modules, headers=a, json={"nfe_config": cleared}).status_code == 200
    saved = client.get(modules, headers=a).json()["nfe_config"]
    assert all(saved[key] == value for key, value in cleared.items())
    updated = client.get(preview, headers=a).json()
    assert "Orientações para correção" not in updated["text_body"]
    assert "Equipe Fiscal" not in updated["html_body"]


@pytest.mark.parametrize(("original", "changed", "cfg", "field"), [
    ("<vNF>1150.00</vNF>", "<vNF>1200.00</vNF>", {}, "Valor Total da NF"),
    ("<qVol>2</qVol>", "<qVol>0</qVol>", {}, "Quantidade de Volumes"),
    ("<vICMS>180.00</vICMS>", "<vICMS>0.00</vICMS>", {"icms_sp_rate": 18}, "ICMS (18% SP)"),
])
def test_correction_preview_warns_for_fiscal_divergences(client, owner, tenants, original, changed, cfg, field):
    a, _ = tenants
    enable(client, owner, "Empresa A")
    client.put("/api/v1/company/modules", headers=a, json={"nfe_config": cfg})
    bad = validate(client, a, xml=DEMO_XML_VALID.replace(original, changed))
    assert [check["field"] for check in bad["checks"] if check["status"] == "error"] == [field]
    route = f"{NFE}/validations/{bad['validation_id']}/reply/correction/preview"
    message = client.get(route, headers=a).json()
    assert message["requires_reissue_notice"] is True
    assert message["divergence_count"] == 1
    for key in ("html_body", "text_body"):
        assert "Ajuste SINIEF 07/2005" in message[key]
        assert "CC-e" in message[key]
        assert "cancelamento e reemissão" in message[key]


def test_pickup_sla_alerts_tracking_and_carrier_actions(client, owner, tenants, monkeypatch):
    a, b = tenants
    assert client.get(PICKUPS, headers=a).status_code == 403
    enable(client, owner, "Empresa A")
    enable(client, owner, "Empresa B")
    a_carrier = carrier(client, a)
    b_carrier = carrier(client, b)
    assert client.put(f"{PICKUPS}/carriers/{a_carrier}", headers=b, json={"name": "Outro"}).status_code == 404
    draft = validate(client, a)
    from_nfe = f"{PICKUPS}/from-nfe/{draft['validation_id']}"
    created = client.post(from_nfe, headers=a).json()
    assert created["status"] == "draft" and created["reference"] == "000438"
    assert client.post(from_nfe, headers=a).json()["id"] == created["id"]
    assert client.post(from_nfe, headers=b).status_code == 404

    delayed = pickup(client, a, a_carrier, notes="Notas internas")
    assert delayed["unconfirmed"] and delayed["overdue"] and delayed["tracking_protocol"].startswith("COL-")
    still_waiting = pickup(client, a, a_carrier, protocol="Confirmado pela central", status="confirmed",
                           expected_on=(date.today() + timedelta(days=3)).isoformat())
    pickup(client, b, b_carrier, reference="Pedido privado de B")
    assert client.put("/api/v1/alerts/config", headers=a,
                      json={"enabled": True, "email_recipients": "logistica@empresa.example", "pickup_sla_hours": 12}).status_code == 200
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "a@empresa-a.com"))
        alert = db.scalar(select(CompanyAlertConfig).where(CompanyAlertConfig.company_id == user.company_id))
        alert.whatsapp_enabled = True
        db.commit()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example")
    monkeypatch.setattr(settings, "smtp_from", "smartflow@example.com")
    monkeypatch.setattr(alerts, "send_email", lambda *args: True)
    monkeypatch.setattr(alerts, "_send_whatsapp", lambda *args, **kwargs: (True, "Aceito"))
    now = utcnow() + timedelta(hours=13)
    monkeypatch.setattr(pickups, "utcnow", lambda: now)
    rows = client.get(PICKUPS, headers=a).json()
    assert next(row for row in rows if row["id"] == still_waiting["id"])["stalled"]
    assert pickups.check_overdue_pickup_alerts() == 6
    assert pickups.check_overdue_pickup_alerts() == 0
    logs = client.get("/api/v1/alerts/logs", headers=a).json()
    assert {row["event_type"] for row in logs} == {"pickup_overdue", "pickup_unconfirmed", "pickup_stalled"}
    assert {row["channel"] for row in logs} == {"email", "whatsapp"}

    path = f"{PICKUPS}/{delayed['id']}"
    assert client.get(f"{path}/links", headers=b).status_code == 404
    links = client.get(f"{path}/links", headers=a).json()
    tracking = {"token": links["tracking_token"]}
    updater = {"token": links["carrier_token"]}
    assert links["tracking_token"] != links["carrier_token"]
    assert not {"reference", "protocol", "notes", "origin", "carrier_id"} & client.post(f"{PUBLIC}/track", json=tracking).json().keys()
    assert client.post(f"{PUBLIC}/carrier", json=tracking).status_code == 404
    assert client.post(f"{PUBLIC}/track", json=updater).status_code == 404
    assert client.post(f"{path}/followups", headers=a, json={"detail": "Contato interno"}).status_code == 201
    monkeypatch.setattr(nfe_replies, "send_email", lambda *args: False)
    reminder = client.post(f"{path}/reminder", headers=a).json()
    assert reminder["event"]["kind"] == "reminder"
    assert all(value in reminder["mailto"] for value in links.values())
    change = client.post(f"{PUBLIC}/carrier/update", json={**updater, "protocol": "CARR-12", "status": "collected"})
    assert change.status_code == 200, change.text
    assert client.post(f"{PUBLIC}/carrier/update", json={**updater, "protocol": "", "status": "confirmed"}).status_code == 409
    proof = client.post(f"{PUBLIC}/carrier/proof", data=updater, files={"file": ("comprovante.pdf", b"%PDF-demo", "application/pdf")})
    assert proof.status_code == 201, proof.text
    public = client.post(f"{PUBLIC}/track", json=tracking)
    assert public.headers["cache-control"] == "no-store"
    assert public.json()["status"] == "Coletada"
    assert [entry["status"] for entry in public.json()["history"]] == ["Comprovante recebido", "Coletada", "Solicitada"]
    assert "CARR-12" not in public.text and "Contato interno" not in public.text
    history = client.get(f"{path}/history", headers=a).json()
    assert {"followup", "proof", "reminder", "status"} <= {entry["kind"] for entry in history}
    proof_url = f"{path}/proofs/{history[0]['id']}"
    assert client.get(proof_url, headers=b).status_code == 404
    assert client.get(proof_url, headers=a).content == b"%PDF-demo"
    assert client.post(f"{path}/links/carrier/revoke", headers=a).json()["carrier_token"] is None
    assert client.post(f"{PUBLIC}/carrier", json=updater).status_code == 404
    rotated = client.post(f"{path}/links/tracking/regenerate", headers=a).json()
    assert client.post(f"{PUBLIC}/track", json=tracking).status_code == 404
    assert client.post(f"{PUBLIC}/track", json={"token": rotated["tracking_token"]}).status_code == 200
    csv = client.get(f"{PICKUPS}/report/csv", headers=a).content.decode("utf-8-sig")
    assert "Dias de atraso" in csv and delayed["reference"] in csv and "Pedido privado de B" not in csv
    xlsx = client.get(f"{PICKUPS}/report/xlsx", headers=a)
    sheet = load_workbook(io.BytesIO(xlsx.content), read_only=True).active
    assert sheet["A2"].value == "Transportadora Exemplo"
