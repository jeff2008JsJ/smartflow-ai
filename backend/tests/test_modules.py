from unittest.mock import patch
from tests.conftest import invite_user
from app import assistant
from app.automations import run_due_automations
from app.config import settings


def test_process_crud(client, tenants):
    a, _ = tenants
    r = client.post("/api/v1/processes", headers=a, json={"title": "Fechamento mensal", "due_date": "2020-01-01", "priority": "high"})
    assert r.status_code == 201
    pid = r.json()["id"]
    body = r.json() | {"status": "in_progress"}
    assert client.put(f"/api/v1/processes/{pid}", headers=a, json=body).json()["status"] == "in_progress"
    summary = client.get("/api/v1/reports/summary", headers=a).json()
    assert summary["processes"]["overdue"] == 1 and summary["processes"]["open"] == 1
    csv = client.get("/api/v1/reports/processes.csv", headers=a).text
    assert "Fechamento mensal" in csv
    assert client.delete(f"/api/v1/processes/{pid}", headers=a).status_code == 204


def test_member_permissions_on_automations(client, tenants):
    a, _ = tenants
    member = invite_user(client, a, "m@empresa-a.com", "member")
    body = {"name": "Teste", "action_type": "log", "action_config": {"message": "oi"}}
    assert client.post("/api/v1/automations", headers=member, json=body).status_code == 403
    aid = client.post("/api/v1/automations", headers=a, json=body).json()["id"]
    assert client.post(f"/api/v1/automations/{aid}/run", headers=member).json()["status"] == "success"


def test_automation_create_process_and_schedule(client, tenants):
    a, _ = tenants
    body = {"name": "Checklist diário", "trigger_type": "schedule", "interval_minutes": 60, "action_type": "create_process",
            "action_config": {"title": "Conferir caixa {data}", "priority": "high"}, "minutes_saved": 30}
    r = client.post("/api/v1/automations", headers=a, json=body)
    assert r.status_code == 201 and r.json()["next_run_at"]
    aid = r.json()["id"]
    run = client.post(f"/api/v1/automations/{aid}/run", headers=a).json()
    assert run["status"] == "success" and "Conferir caixa" in run["output"]
    assert len(client.get("/api/v1/processes", headers=a).json()) == 1
    assert client.get("/api/v1/reports/summary", headers=a).json()["hours_saved_30d"] == 0.5
    assert client.post("/api/v1/automations", headers=a, json=body | {"interval_minutes": None}).status_code == 422


def test_scheduler_runs_due(client, tenants):
    a, _ = tenants
    from app.database import SessionLocal
    from app.models import Automation, utcnow
    from datetime import timedelta
    aid = client.post("/api/v1/automations", headers=a, json={"name": "Agendada", "trigger_type": "schedule", "interval_minutes": 5,
                                                                "action_type": "log", "action_config": {"message": "ok"}}).json()["id"]
    with SessionLocal() as db:
        db.get(Automation, aid).next_run_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert run_due_automations() == 1
    runs = client.get(f"/api/v1/automations/runs?automation_id={aid}", headers=a).json()
    assert runs[0]["trigger"] == "schedule"
    assert run_due_automations() == 0


def test_webhook_automation(client, tenants):
    a, _ = tenants
    integ = client.post("/api/v1/integrations", headers=a, json={"name": "ERP", "url": "https://example.com/hook", "secret": "s3cr3t"}).json()
    assert integ["has_secret"] and "secret" not in integ
    aid = client.post("/api/v1/automations", headers=a, json={"name": "Avisar ERP", "action_type": "webhook",
                                                                "action_config": {"integration_id": integ["id"], "message": "x"}}).json()["id"]
    with patch("app.automations.send_webhook", return_value=(200, "ok")) as sent:
        assert client.post(f"/api/v1/automations/{aid}/run", headers=a).json()["status"] == "success"
        assert sent.call_args.args[1] == "s3cr3t"
    with patch("app.automations.send_webhook", return_value=(500, "erro")):
        assert client.post(f"/api/v1/automations/{aid}/run", headers=a).json()["status"] == "failed"


def test_webhook_blocks_private_when_disabled(monkeypatch):
    from app.webhooks import WebhookError, check_destination
    import pytest
    monkeypatch.setattr(settings, "allow_private_webhooks", False)
    with pytest.raises(WebhookError):
        check_destination("http://127.0.0.1:8000/")


def test_production_defaults_disable_private_webhooks():
    from app.config import Settings
    assert Settings(environment="production", jwt_secret_key="x" * 40).allow_private_webhooks is False
    assert Settings(environment="development").allow_private_webhooks is True


def test_documents_docx_unescapes_entities(client, tenants):
    import io
    import zipfile
    a, _ = tenants
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>A &amp; B &lt; 10</w:t></w:r></w:p></w:body></w:document>")
    r = client.post("/api/v1/documents", headers=a, files={"file": ("nota.docx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert r.status_code == 201, r.text
    text = client.get(f"/api/v1/documents/{r.json()['id']}/text", headers=a).json()["text"]
    assert "A & B < 10" in text


def test_documents_csv_analysis(client, tenants):
    a, _ = tenants
    data = "nome;valor\nAna;10\nBia;\nAna;10\n".encode()
    r = client.post("/api/v1/documents", headers=a, files={"file": ("vendas.csv", data, "text/csv")})
    assert r.status_code == 201, r.text
    info = r.json()["analysis"]
    assert info["rows"] == 3 and info["empty_cells"] == 1 and info["duplicate_rows"] == 1
    did = r.json()["id"]
    assert client.get(f"/api/v1/documents/{did}/download", headers=a).content == data
    assert "Ana" in client.get(f"/api/v1/documents/{did}/text", headers=a).json()["text"]
    assert client.post("/api/v1/documents", headers=a, files={"file": ("x.exe", b"MZ", "x")}).status_code == 415
    assert client.delete(f"/api/v1/documents/{did}", headers=a).status_code == 204


def test_documents_configured_upload_limit(client, tenants, monkeypatch):
    a, _ = tenants
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    limit = 1024 * 1024
    url = "/api/v1/documents"
    config = client.get(f"{url}/upload-config", headers=a)
    assert config.status_code == 200
    assert config.json() == {"max_upload_mb": 1}

    accepted = client.post(url, headers=a, files={"file": ("equal.txt", b"x" * limit, "text/plain")})
    assert accepted.status_code == 201
    assert accepted.json()["size_bytes"] == limit

    empty = client.post(url, headers=a, files={"file": ("empty.txt", b"", "text/plain")})
    assert empty.status_code == 400

    rejected = client.post(url, headers=a, files={"file": ("over.txt", b"x" * (limit + 1), "text/plain")})
    assert rejected.status_code == 413
    assert rejected.json()["detail"] == "Arquivo maior que 1 MB."


def test_documents_xlsx(client, tenants):
    import io
    from openpyxl import Workbook
    a, _ = tenants
    wb = Workbook()
    wb.active.append(["Produto", "Qtd"])
    wb.active.append(["Caneta", 3])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/v1/documents", headers=a, files={"file": ("estoque.xlsx", buf.getvalue(), "application/vnd.ms-excel")})
    assert r.json()["analysis"]["columns"] == ["Produto", "Qtd"]


def test_assistant_not_configured(client, tenants):
    a, _ = tenants
    assert client.get("/api/v1/assistant/status", headers=a).json()["configured"] is False
    assert client.post("/api/v1/assistant/chat", headers=a, json={"message": "oi"}).status_code == 503


def test_assistant_chat_uses_company_context(client, tenants, monkeypatch):
    a, b = tenants
    monkeypatch.setattr(settings, "model_api_key", "fake")
    client.post("/api/v1/processes", headers=a, json={"title": "Processo secreto A"})
    client.post("/api/v1/processes", headers=b, json={"title": "Processo da B"})
    seen = {}

    def fake(system, messages):
        seen["system"], seen["messages"] = system, messages
        return "Resposta"
    monkeypatch.setattr(assistant, "call_model", fake)
    r = client.post("/api/v1/assistant/chat", headers=a, json={"message": "Quais processos?"})
    assert r.json()["content"] == "Resposta"
    assert "Processo secreto A" in seen["system"] and "Processo da B" not in seen["system"]
    assert len(client.get("/api/v1/assistant/history", headers=a).json()) == 2
    assert client.get("/api/v1/assistant/history", headers=b).json() == []


def test_assistant_free_providers_and_custom_base_url(client, tenants, monkeypatch):
    a, _ = tenants
    calls = []

    class FakeResp:
        def __init__(self, body):
            self._body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self._body

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if "generateContent" in url:
            return FakeResp({"candidates": [{"content": {"parts": [{"text": "Resposta Gemini"}]}}]})
        return FakeResp({"choices": [{"message": {"content": f"OK:{kwargs['json']['model']}"}}]})

    monkeypatch.setattr(assistant.httpx, "post", fake_post)

    # Groq (OpenAI-compatible)
    monkeypatch.setattr(settings, "model_provider", "groq")
    monkeypatch.setattr(settings, "model_api_key", "gsk_test")
    monkeypatch.setattr(settings, "model_base_url", "")
    monkeypatch.setattr(settings, "model_name", "")
    assert assistant.call_model("sys", [{"role": "user", "content": "oi"}]) == f"OK:{settings.groq_model}"
    assert calls[-1][0] == "https://api.groq.com/openai/v1/chat/completions"
    assert calls[-1][1]["headers"]["Authorization"] == "Bearer gsk_test"

    # Google Gemini
    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "gem_test")
    assert assistant.call_model("sys", [{"role": "user", "content": "oi"}, {"role": "assistant", "content": "olá"}]) == "Resposta Gemini"
    assert calls[-1][0].endswith(f"/models/{settings.gemini_model}:generateContent")
    assert calls[-1][1]["headers"]["x-goog-api-key"] == "gem_test"
    assert calls[-1][1]["json"]["contents"][1]["role"] == "model"

    # Ollama local (sem precisar de MODEL_API_KEY)
    monkeypatch.setattr(settings, "model_provider", "ollama")
    monkeypatch.setattr(settings, "model_api_key", "")
    monkeypatch.setattr(settings, "ollama_base_url", "http://localhost:11434")
    assert client.get("/api/v1/assistant/status", headers=a).json() == {"configured": True, "provider": "ollama", "fallback_provider": None, "web_search_supported": True}
    assert assistant.call_model("sys", [{"role": "user", "content": "oi"}]) == f"OK:{settings.ollama_model}"
    assert calls[-1][0] == "http://localhost:11434/v1/chat/completions"
    assert calls[-1][1]["headers"] == {}

    # Custom OpenAI-compatible MODEL_BASE_URL + MODEL_NAME
    monkeypatch.setattr(settings, "model_provider", "openai")
    monkeypatch.setattr(settings, "model_api_key", "custom_key")
    monkeypatch.setattr(settings, "model_base_url", "https://openrouter.ai/api/v1/")
    monkeypatch.setattr(settings, "model_name", "meta-llama/llama-3.3-70b-instruct:free")
    assert assistant.call_model("sys", [{"role": "user", "content": "oi"}]) == "OK:meta-llama/llama-3.3-70b-instruct:free"
    assert calls[-1][0] == "https://openrouter.ai/api/v1/chat/completions"


def test_assistant_retry_and_gemini_edge_cases(monkeypatch):
    import httpx
    import pytest
    from app import assistant
    from app.config import settings

    monkeypatch.setattr(assistant.time, "sleep", lambda _: None)
    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "gem_test")
    monkeypatch.setattr(settings, "model_base_url", "")
    monkeypatch.setattr(settings, "model_name", "")

    attempts = {"n": 0}

    class FakeResp:
        def __init__(self, status_code, data):
            self.status_code = status_code
            self._data = data
            self.text = str(data)

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=httpx.Request("POST", "https://example.com"), response=self)

        def json(self):
            return self._data

    def flaky_post(url, **kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ConnectError("transient")
        return FakeResp(200, {"candidates": [{"content": {"parts": [{"thought": True, "text": "interno"}, {"text": "Final"}]}}]})

    monkeypatch.setattr(assistant.httpx, "post", flaky_post)
    assert assistant.call_model("sys", [{"role": "user", "content": "oi"}]) == "Final"
    assert attempts["n"] == 2

    monkeypatch.setattr(assistant.httpx, "post", lambda url, **kwargs: FakeResp(200, {"candidates": []}))
    with pytest.raises(assistant.ProviderError, match="não retornou texto"):
        assistant.call_model("sys", [{"role": "user", "content": "oi"}])


def test_documents_ocr_image_and_rerun(client, tenants, monkeypatch):
    from app import ocr
    from app.config import settings

    a, _ = tenants
    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "gem_test")

    class FakeResp:
        status_code = 200
        text = "ok"

        def raise_for_status(self):
            return None

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "NF-e 12345 Valor R$ 1.250,00"}]}}]}

    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResp()

    monkeypatch.setattr("app.assistant.httpx.post", fake_post)

    # Upload PNG triggers Gemini OCR automatically
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    r = client.post("/api/v1/documents", headers=a, files={"file": ("nota.png", png_bytes, "image/png")})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["analysis"]["type"] == "imagem"
    assert doc["analysis"]["ocr"] is True
    assert doc["analysis"]["ocr_engine"] == "gemini-ocr"
    assert calls[-1][1]["json"]["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/png"

    text_resp = client.get(f"/api/v1/documents/{doc['id']}/text", headers=a)
    assert text_resp.status_code == 200
    assert "NF-e 12345" in text_resp.json()["text"]

    # Re-run OCR endpoint works for images/PDFs
    rerun = client.post(f"/api/v1/documents/{doc['id']}/ocr", headers=a)
    assert rerun.status_code == 200
    assert rerun.json()["analysis"]["ocr"] is True
    assert ocr.is_image_ext(".jpg") is True


def test_nfe_validator_ok_and_errors():
    from app.nfe import validate_nfe_data

    valid_nfe = {
        "nf_number": "9001",
        "series": "1",
        "issue_date": "03-12-2026",
        "access_key": "29261211222333000181550010000090011014003584",
        "is_preview": True,
        "natureza_operacao": "SAIDA DIVERSAS",
        "emitter_name": "PARCEIRO EXEMPLO REFRIGERACAO LTDA",
        "emitter_cnpj": "11.222.333/0001-81",
        "emitter_uf": "BA",
        "recipient_name": "EMPRESA DESTINO EXEMPLO S.A",
        "recipient_cnpj": "11.222.333/0001-81",
        "carrier_name": "PACIFICO LOG LOGISTICA E TRANSPORTES - EIRELI",
        "freight_mode": "1 - Destinatário",
        "volumes_qty": 5,
        "gross_weight": 100.0,
        "net_weight": 100.0,
        "products_total": 206.0,
        "ipi_total": 30.90,
        "icms_base": 206.0,
        "icms_total": 24.72,
        "other_expenses": 0.0,
        "invoice_total": 236.90,
        "items": [
            {"code": "020000C001", "description": "COMPRESSOR", "ncm": "84189900", "cst": "0900", "cfop": "6949", "qty": 4, "unit_value": 20.0, "total_value": 80.0},
            {"code": "020000C002", "description": "CONTROLADOR", "ncm": "84189900", "cst": "0102", "cfop": "6949", "qty": 8, "unit_value": 6.0, "total_value": 48.0},
            {"code": "020000F001", "description": "FILTRO", "ncm": "84189900", "cst": "400", "cfop": "6949", "qty": 10, "unit_value": 2.0, "total_value": 20.0},
            {"code": "020000M002", "description": "MICRO MOTOR", "ncm": "84189900", "cst": "0900", "cfop": "6949", "qty": 10, "unit_value": 4.6, "total_value": 46.0},
            {"code": "020000F002", "description": "FONTE", "ncm": "84189900", "cst": "0900", "cfop": "6949", "qty": 4, "unit_value": 2.0, "total_value": 8.0},
            {"code": "020000R001", "description": "REGUA", "ncm": "84189900", "cst": "0900", "cfop": "6949", "qty": 1, "unit_value": 4.0, "total_value": 4.0},
        ],
    }
    wb_ref = {
        "sheets": ["STAs", "Impostos", "Chamados"],
        "sta": {"fantasia": "Parceiro Exemplo Refrigeração", "cod_sta": "10001", "uf": "BA", "transportadora": "Pac. Log."},
        "taxes_by_uf": {"BA": {"ipi_rate": 0.15, "icms_rate": 0.12, "ncm": "84189900", "cst": "0900", "cfop": "6949"}},
        "months_used": ["2026-10", "2026-11"],
        "expected_items": {
            "020000C001": {"qty": 4, "total": 80.0, "unit_value": 20.0, "description": "COMPRESSOR"},
            "020000C002": {"qty": 8, "total": 48.0, "unit_value": 6.0, "description": "CONTROLADOR"},
            "020000F001": {"qty": 10, "total": 20.0, "unit_value": 2.0, "description": "FILTRO"},
            "020000M002": {"qty": 10, "total": 46.0, "unit_value": 4.6, "description": "MICRO MOTOR"},
            "020000F002": {"qty": 4, "total": 8.0, "unit_value": 2.0, "description": "FONTE"},
            "020000R001": {"qty": 1, "total": 4.0, "unit_value": 4.0, "description": "REGUA"},
        },
    }
    res_ok = validate_nfe_data(valid_nfe, workbook_ref=wb_ref)
    assert res_ok["decision"] == "LIBERAR"
    assert res_ok["errors_count"] == 0

    bad_nfe = {
        **valid_nfe,
        "freight_mode": "0 - Emitente (CIF)",
        "volumes_qty": 0,
        "gross_weight": 5.0,
        "net_weight": 10.0,
        "ipi_total": 0.0,
        "icms_total": 0.0,
        "items": [{"code": "020000C001", "description": "COMPRESSOR", "ncm": "99999999", "cst": "0500", "cfop": "5102", "qty": 2, "unit_value": 20.0, "total_value": 40.0}],
    }
    res_bad = validate_nfe_data(bad_nfe, workbook_ref=wb_ref)
    assert res_bad["decision"] == "CORRIGIR_STA"
    assert res_bad["errors_count"] >= 6
    assert "ajustes" in res_bad["sta_message"]


def test_security_hardening_headers_csv_and_logo(client, tenants):
    h, _ = tenants

    # 1. Cabeçalhos de segurança (CSP, Permissions-Policy, Cache-Control em auth)
    health = client.get("/health")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert "default-src 'none'" in health.headers.get("Content-Security-Policy", "")
    assert "camera=()" in health.headers.get("Permissions-Policy", "")
    auth_resp = client.get("/api/v1/auth/bootstrap-status")
    assert auth_resp.headers.get("Cache-Control") == "no-store"

    # 2. Proteção contra CSV Formula Injection na exportação de processos
    r = client.post("/api/v1/processes", headers=h, json={"title": "=CMD|' /C calc'!A0", "priority": "high"})
    assert r.status_code == 201
    csv_resp = client.get("/api/v1/reports/processes.csv", headers=h)
    assert csv_resp.status_code == 200
    assert "'=CMD" in csv_resp.text

    # 3. Rejeição de arquivo falso disfarçado de PNG e URL protocol-relative no branding
    bad_logo = client.post("/api/v1/company/branding/logo", headers=h,
                           files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")})
    assert bad_logo.status_code == 415
    bad_url = client.put("/api/v1/company/branding", headers=h, json={
        "brand_name": "SmartFlow", "logo_url": "//evil.example/x.png",
        "primary_color": "#173b65", "accent_color": "#287c87",
    })
    assert bad_url.status_code == 422


def test_per_company_nfe_module_toggle_rules_and_generic_mode(client, owner, tenants):
    h1, h2 = tenants
    from app.nfe import validate_nfe_data

    # 1. Ambas empresas novas começam com Validador NF-e desligado e sem regras específicas
    m1 = client.get("/api/v1/company/modules", headers=h1).json()
    m2 = client.get("/api/v1/company/modules", headers=h2).json()
    assert m1["enabled_modules"]["nfe_validator"] is False
    assert m2["enabled_modules"]["nfe_validator"] is False
    assert m1["nfe_config"]["recipient_cnpj"] == ""
    assert m1["nfe_config"]["allowed_ncms"] == []
    assert m1["rptg_preset"]["use_rptg_workbook"] is True

    # 2. Chamada ao endpoint com módulo desativado retorna 403
    doc_up = client.post("/api/v1/documents", headers=h1, files={"file": ("nf.txt", b"NF-e", "text/plain")})
    assert doc_up.status_code == 201
    blocked = client.post("/api/v1/nfe/validate", headers=h1, json={"nfe_document_id": doc_up.json()["id"]})
    assert blocked.status_code == 403

    # 3. Admin da plataforma ativa o módulo apenas para Empresa A; Empresa B segue desligada
    companies = client.get("/api/v1/platform/companies", headers=owner).json()
    c1_id = next(c["id"] for c in companies if c["name"] == "Empresa A")
    upd = client.put(
        f"/api/v1/platform/companies/{c1_id}/modules",
        headers=owner,
        json={"enabled_modules": {"nfe_validator": True}},
    )
    assert upd.status_code == 200
    assert upd.json()["enabled_modules"]["nfe_validator"] is True
    assert client.get("/api/v1/company/modules", headers=h2).json()["enabled_modules"]["nfe_validator"] is False

    # 4. Empresa 1 salva suas próprias regras fiscais genéricas
    save = client.put(
        "/api/v1/company/modules",
        headers=h1,
        json={
            "nfe_config": {
                "recipient_cnpj": "11.222.333/0001-81",
                "allowed_ncms": ["12345678"],
                "allowed_csts": ["000"],
                "require_fob": False,
                "ipi_rate": None,
                "icms_sp_rate": None,
                "icms_other_rate": None,
                "require_volumes_weight": False,
                "partner_label": "fornecedor",
                "use_rptg_workbook": False,
            }
        },
    )
    assert save.status_code == 200
    cfg = save.json()["nfe_config"]

    # 5. Validação genérica (sem planilha RPTG, frete CIF, outro CNPJ/NCM/CST) => LIBERAR
    generic_nfe = {
        "nf_number": "999",
        "emitter_name": "Fornecedor Generico LTDA",
        "emitter_cnpj": "00.000.000/0001-91",
        "emitter_uf": "MG",
        "recipient_cnpj": "11.222.333/0001-81",
        "natureza_operacao": "VENDA DE MERCADORIA",
        "freight_mode": "0 - Emitente (CIF)",
        "carrier_name": "Correios",
        "volumes_qty": 0,
        "gross_weight": 0.0,
        "net_weight": 0.0,
        "products_total": 500.0,
        "ipi_total": 0.0,
        "icms_total": 0.0,
        "invoice_total": 500.0,
        "items": [{"code": "PROD-1", "description": "PRODUTO", "ncm": "12345678", "cst": "000", "cfop": "6102", "qty": 5, "unit_value": 100.0, "total_value": 500.0}],
    }
    res = validate_nfe_data(generic_nfe, workbook_ref=None, nfe_config=cfg)
    assert res["decision"] == "LIBERAR"
    assert res["errors_count"] == 0
    assert "fornecedor" not in res["sta_message"] or "liberada" in res["sta_message"].lower()


def test_assistant_web_search_gemini_grounding(client, tenants, monkeypatch):
    from app.config import settings
    h, _ = tenants
    captured = {}

    class FakeResp:
        status_code = 200
        def raise_for_status(self):
            return None
        def json(self):
            return {
                "candidates": [{
                    "content": {"parts": [{"text": "A alíquota interestadual padrão é 12% ou 7%."}]},
                    "groundingMetadata": {
                        "groundingChunks": [
                            {"web": {"title": "Portal NF-e", "uri": "https://www.nfe.fazenda.gov.br"}}
                        ]
                    },
                }]
            }

    def fake_post(url, timeout=None, headers=None, json=None):
        captured["url"] = url
        captured["json"] = json
        return FakeResp()

    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "fake-key")
    monkeypatch.setattr("app.assistant._gemini_grounding_disabled_until", 0.0)
    monkeypatch.setattr("app.assistant.httpx.post", fake_post)

    r = client.post("/api/v1/assistant/chat", headers=h, json={"message": "Qual a alíquota de ICMS?", "web_search": True})
    assert r.status_code == 200, r.text
    assert captured["json"].get("tools") == [{"google_search": {}}]
    assert "Fontes da web:" in r.json()["content"]
    assert "https://www.nfe.fazenda.gov.br" in r.json()["content"]


def test_assistant_web_search_gemini_quota_fallback(client, tenants, monkeypatch):
    from app.config import settings
    h, _ = tenants
    calls = []

    class FakeResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
        def raise_for_status(self):
            return None
        def json(self):
            return self._body

    def fake_post(url, timeout=None, headers=None, json=None):
        calls.append(json)
        if json and json.get("tools"):
            return FakeResp(429, {"error": {"code": 429, "message": "quota exceeded"}})
        return FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "Alíquota 12% ou 7% conforme estado."}]}}]})

    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "fake-key")
    monkeypatch.setattr("app.assistant._gemini_grounding_disabled_until", 0.0)
    monkeypatch.setattr("app.assistant.httpx.post", fake_post)
    monkeypatch.setattr(
        "app.assistant._fetch_web_results",
        lambda q, max_results=5: [("Tabela ICMS", "https://exemplo.gov.br/icms", "12% e 7% interestadual")],
    )

    r = client.post("/api/v1/assistant/chat", headers=h, json={"message": "ICMS interestadual?", "web_search": True})
    assert r.status_code == 200, r.text
    assert len(calls) == 2
    assert calls[0].get("tools") == [{"google_search": {}}]
    assert "tools" not in calls[1]
    assert "Tabela ICMS" in calls[1]["system_instruction"]["parts"][0]["text"]
    assert "https://exemplo.gov.br/icms" in r.json()["content"]


def test_assistant_fallback_provider_on_429(client, tenants, monkeypatch):
    import httpx as _httpx
    from app.config import settings
    h, _ = tenants
    urls = []

    class FakeResp:
        def __init__(self, status_code, body, url):
            self.status_code = status_code
            self._body = body
            self.text = str(body)
            self._req = _httpx.Request("POST", url)
        def raise_for_status(self):
            if self.status_code >= 400:
                raise _httpx.HTTPStatusError("err", request=self._req, response=self)
        def json(self):
            return self._body

    def fake_post(url, timeout=None, headers=None, json=None):
        urls.append(url)
        if "generativelanguage" in url:
            return FakeResp(429, {"error": "rate limit"}, url)
        return FakeResp(200, {"choices": [{"message": {"content": "Resposta via Groq fallback"}}]}, url)

    monkeypatch.setattr("app.assistant.time.sleep", lambda _: None)
    monkeypatch.setattr(settings, "model_provider", "gemini")
    monkeypatch.setattr(settings, "model_api_key", "gem-key")
    monkeypatch.setattr(settings, "fallback_model_provider", "groq")
    monkeypatch.setattr(settings, "fallback_model_api_key", "gsk-key")
    monkeypatch.setattr("app.assistant.httpx.post", fake_post)

    st = client.get("/api/v1/assistant/status", headers=h).json()
    assert st["fallback_provider"] == "groq"

    r = client.post("/api/v1/assistant/chat", headers=h, json={"message": "Teste fallback"})
    assert r.status_code == 200, r.text
    assert r.json()["content"] == "Resposta via Groq fallback"
    assert any("generativelanguage" in u for u in urls)
    assert any("api.groq.com" in u for u in urls)


def test_email_inbox_webhook_imap_xml_ocr_xlsx_and_auto_nfe(client, tenants, owner, monkeypatch):
    import base64
    import io
    from email.message import EmailMessage
    from openpyxl import Workbook

    a, b = tenants

    # Enable NF-e validator for tenant A (company 2) with generic config
    companies = client.get("/api/v1/platform/companies", headers=owner).json()
    cid_a = next(c["id"] for c in companies if c["name"] == "Empresa A")
    r_mod = client.put(f"/api/v1/platform/companies/{cid_a}/modules", headers=owner, json={"enabled_modules": {"nfe_validator": True}})
    assert r_mod.status_code == 200, r_mod.text

    # Configure email inbox for tenant A
    cfg = client.get("/api/v1/email-inbox/config", headers=a).json()
    assert cfg["webhook_url"].startswith("http")
    assert cfg["has_password"] is False

    upd = client.put("/api/v1/email-inbox/config", headers=a, json={
        "enabled": True,
        "imap_host": "outlook.office365.com",
        "imap_port": 993,
        "imap_use_ssl": True,
        "imap_username": "notas@empresa-a.com",
        "imap_password": "app-secret-password",
        "imap_folder": "INBOX",
        "auto_validate_nfe": True,
    })
    assert upd.status_code == 200, upd.text
    assert upd.json()["has_password"] is True
    assert "imap_password" not in upd.json()

    # Rotate webhook token
    rot = client.post("/api/v1/email-inbox/rotate-token", headers=a).json()
    assert rot["webhook_url"] != cfg["webhook_url"]
    token = rot["webhook_url"].rsplit("/", 1)[-1]

    # Build a valid SEFAZ NF-e XML, a tiny XLSX, and a PNG (mock OCR)
    nfe_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <nfeProc xmlns="http://www.portalfiscal.inf.br/nfe">
      <NFe>
        <infNFe Id="NFe35261211222333000181550010000012341000012345">
          <ide><nNF>1234</nNF><serie>1</serie><dhEmi>2026-12-08T10:00:00-03:00</dhEmi><natOp>REMESSA EM GARANTIA</natOp></ide>
          <emit><CNPJ>11222333000181</CNPJ><xNome>Fornecedor Exemplo Ltda</xNome><enderEmit><UF>SP</UF></enderEmit></emit>
          <dest><CNPJ>11222333000181</CNPJ><xNome>Empresa A Ltda</xNome></dest>
          <det nItem="1">
            <prod><cProd>P-100</cProd><xProd>Componente</xProd><NCM>84189900</NCM><CFOP>5949</CFOP><qCom>2</qCom><vUnCom>100.00</vUnCom><vProd>200.00</vProd></prod>
            <imposto><ICMS><ICMS00><orig>0</orig><CST>00</CST></ICMS00></ICMS></imposto>
          </det>
          <total><ICMSTot><vBC>200.00</vBC><vICMS>36.00</vICMS><vProd>200.00</vProd><vIPI>0.00</vIPI><vOutro>0.00</vOutro><vNF>200.00</vNF></ICMSTot></total>
          <transp><modFrete>1</modFrete><transporta><xNome>Transportadora Sul</xNome></transporta><vol><qVol>2</qVol><pesoL>10.00</pesoL><pesoB>12.00</pesoB></vol></transp>
        </infNFe>
      </NFe>
    </nfeProc>""".encode("utf-8")

    wb_buf = io.BytesIO()
    wb = Workbook()
    ws = wb.active
    ws.append(["Codigo", "Qtd"])
    ws.append(["P-100", 2])
    wb.save(wb_buf)
    xlsx_bytes = wb_buf.getvalue()

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    monkeypatch.setattr("app.documents.extract_text_with_ocr", lambda ext, data: ("NF 1234 print", "mock-ocr"))

    # 1. Outlook / Power Automate JSON+base64 webhook
    wh = client.post(f"/api/v1/email-inbox/webhook/{token}", json={
        "sender": "fornecedor@parceiro.com.br",
        "subject": "NF 1234 emitida SEFAZ + planilha",
        "message_id": "msg-outlook-001",
        "attachments": [
            {"filename": "NFe_1234.xml", "content_type": "application/xml", "content_base64": base64.b64encode(nfe_xml).decode()},
            {"filename": "print_nf.png", "content_type": "image/png", "content_base64": base64.b64encode(png_bytes).decode()},
            {"filename": "controle.xlsx", "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "content_base64": base64.b64encode(xlsx_bytes).decode()},
        ],
    })
    assert wh.status_code == 200, wh.text
    body = wh.json()
    assert body["attachments_count"] == 3
    assert len(body["document_ids"]) == 3
    xml_res = next(r for r in body["nfe_results"] if r["filename"] == "NFe_1234.xml")
    assert xml_res["decision"] == "LIBERAR"
    assert xml_res["nf_number"] == "1234"

    # Deduplication on repeated message_id
    dup = client.post(f"/api/v1/email-inbox/webhook/{token}", json={
        "sender": "fornecedor@parceiro.com.br",
        "subject": "NF 1234 emitida SEFAZ + planilha",
        "message_id": "msg-outlook-001",
        "attachments": [],
    })
    assert dup.status_code == 200
    assert dup.json()["status"] == "skipped"

    # Tenant B cannot see tenant A's logs or documents
    assert client.get("/api/v1/email-inbox/logs", headers=b).json() == []
    assert len(client.get("/api/v1/email-inbox/logs", headers=a).json()) == 1

    # 2. IMAP polling mock
    raw_msg = EmailMessage()
    raw_msg["From"] = "sefaz@fornecedor.com.br"
    raw_msg["Subject"] = "Pre-DANFE XML 5678"
    raw_msg["Message-ID"] = "<imap-msg-5678@fornecedor>"
    raw_msg.set_content("Segue NF em anexo.")
    raw_msg.add_attachment(nfe_xml.replace(b">1234<", b">5678<"), maintype="application", subtype="xml", filename="NFe_5678.xml")
    raw_bytes = raw_msg.as_bytes()

    class FakeIMAP:
        def __init__(self, host, port, timeout=None):
            self.host = host
        def login(self, user, pwd):
            return "OK", []
        def select(self, folder, readonly=True):
            return "OK", [b"1"]
        def uid(self, cmd, *args):
            if cmd == "search":
                return "OK", [b"101"]
            if cmd == "fetch":
                return "OK", [(b"101 (RFC822)", raw_bytes)]
            return "NO", []
        def logout(self):
            return "BYE", []

    monkeypatch.setattr("app.email_inbox.imaplib.IMAP4_SSL", FakeIMAP)
    sync = client.post("/api/v1/email-inbox/sync", headers=a)
    assert sync.status_code == 200, sync.text
    sdata = sync.json()
    assert sdata["processed"] == 1
    assert sdata["errors"] == []
    assert sdata["logs"][0]["nfe_results"][0]["nf_number"] == "5678"
    assert sdata["logs"][0]["nfe_results"][0]["decision"] == "LIBERAR"


def test_demo_login_isolated_fictional_and_rate_limited(client, tenants):
    a, _ = tenants
    # Empresa A cria um processo privado
    p_a = client.post("/api/v1/processes", headers=a, json={"title": "Processo confidencial Empresa A"})
    assert p_a.status_code == 201

    # Visitante entra no modo demonstração em 1 clique
    r = client.post("/api/v1/auth/demo-login")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["is_demo"] is True
    assert body["user"]["is_platform_admin"] is False
    assert "Demo" in body["user"]["company_name"]
    demo_h = {"Authorization": f"Bearer {body['access_token']}"}

    # Demo não acessa Administração SaaS e não enxerga dados da Empresa A
    assert client.get("/api/v1/platform/companies", headers=demo_h).status_code == 403
    demo_procs = client.get("/api/v1/processes", headers=demo_h).json()
    assert all("Empresa A" not in p["title"] for p in demo_procs)
    assert len(demo_procs) >= 2

    # Demo não pode trocar senha
    cp = client.post("/api/v1/auth/change-password", headers=demo_h, json={"current_password": "x", "new_password": "nova-senha-1234"})
    assert cp.status_code == 403

    # Demo já vem com 2 XMLs fictícios prontos e módulo NF-e habilitado
    docs = client.get("/api/v1/documents", headers=demo_h).json()
    xml_docs = [d for d in docs if d["original_name"].endswith(".xml")]
    assert len(xml_docs) == 2

    # Validação em lote dos 2 XMLs fictícios: 1 Liberar + 1 Corrigir
    batch = client.post(
        "/api/v1/nfe/validate-batch",
        headers=demo_h,
        json={"nfe_document_ids": [d["id"] for d in xml_docs]},
    )
    assert batch.status_code == 200, batch.text
    bdata = batch.json()
    assert bdata["summary"]["total"] == 2
    assert bdata["summary"]["approved"] == 1
    assert bdata["summary"]["needs_correction"] == 1
    assert bdata["summary"]["failed"] == 0

    # Rate limit no endpoint demo-login (15 requisições na janela)
    for _ in range(14):
        assert client.post("/api/v1/auth/demo-login").status_code == 200
    assert client.post("/api/v1/auth/demo-login").status_code == 429


def test_nfe_batch_export_xlsx_csv_and_formula_injection_protection(client, tenants, owner):
    import io
    from openpyxl import load_workbook

    a, b = tenants
    comp_a = client.get("/api/v1/auth/me", headers=a).json()["company_id"]
    en = client.put(
        f"/api/v1/platform/companies/{comp_a}/modules",
        headers=owner,
        json={
            "enabled_modules": {"nfe_validator": True},
            "nfe_config": {
                "recipient_cnpj": "11222333000181",
                "allowed_ncms": ["84189900"],
                "allowed_csts": ["0900"],
                "ipi_rate": 15.0,
                "icms_sp_rate": 18.0,
                "require_fob": True,
            },
        },
    )
    assert en.status_code == 200, en.text

    # XML com nome de emitente tentando formula injection (=CMD(...))
    xml_ok = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00"><NFe><infNFe Id="NFe35261222333444000155550010000007771000007771" versao="4.00">
<ide><nNF>777</nNF><serie>1</serie><dhEmi>2026-12-10T10:00:00-03:00</dhEmi><natOp>Venda de mercadoria</natOp></ide>
<emit><CNPJ>22333444000181</CNPJ><xNome>=HYPERLINK("http://evil.example","Fornecedor")</xNome><enderEmit><UF>SP</UF></enderEmit></emit>
<dest><CNPJ>11222333000181</CNPJ><xNome>Comprador Ficticio</xNome></dest>
<det nItem="1"><prod><cProd>P1</cProd><xProd>Item</xProd><NCM>84189900</NCM><CFOP>5949</CFOP><qCom>1</qCom><vUnCom>1000.00</vUnCom><vProd>1000.00</vProd></prod><imposto><ICMS><ICMSSN900><orig>0</orig><CSOSN>900</CSOSN></ICMSSN900></ICMS></imposto></det>
<total><ICMSTot><vBC>1000.00</vBC><vICMS>180.00</vICMS><vProd>1000.00</vProd><vIPI>150.00</vIPI><vNF>1150.00</vNF></ICMSTot></total>
<transp><modFrete>1</modFrete><transporta><CNPJ>33444555000166</CNPJ><xNome>Transp</xNome></transporta><vol><qVol>1</qVol><pesoL>5.0</pesoL><pesoB>6.0</pesoB></vol></transp>
</infNFe></NFe></nfeProc>"""

    up_a = client.post("/api/v1/documents", headers=a, files={"file": ("nf_777.xml", xml_ok.encode("utf-8"), "application/xml")})
    assert up_a.status_code == 201
    doc_a_id = up_a.json()["id"]

    # Empresa B sobe um documento para garantir isolamento no lote
    up_b = client.post("/api/v1/documents", headers=b, files={"file": ("nf_b.xml", xml_ok.encode("utf-8"), "application/xml")})
    assert up_b.status_code == 201
    doc_b_id = up_b.json()["id"]

    # Export CSV
    csv_r = client.post(
        "/api/v1/nfe/export-batch",
        headers=a,
        json={"nfe_document_ids": [doc_a_id, doc_b_id], "format": "csv"},
    )
    assert csv_r.status_code == 200, csv_r.text
    assert "text/csv" in csv_r.headers["content-type"]
    csv_text = csv_r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in csv_text
    assert "Liberar" in csv_text
    assert "Documento não encontrado nesta empresa." in csv_text

    # Export XLSX
    xlsx_r = client.post(
        "/api/v1/nfe/export-batch",
        headers=a,
        json={"nfe_document_ids": [doc_a_id], "format": "xlsx"},
    )
    assert xlsx_r.status_code == 200, xlsx_r.text
    assert "spreadsheetml" in xlsx_r.headers["content-type"]
    wb = load_workbook(io.BytesIO(xlsx_r.content))
    assert "Resumo" in wb.sheetnames
    assert "Notas Fiscais" in wb.sheetnames
    ws = wb["Notas Fiscais"]
    # Coluna F (index 6) é Fornecedor / Emitente — deve estar protegida contra formula injection
    assert str(ws["F2"].value).startswith("'=HYPERLINK")
    assert ws["B2"].value == "Liberar"


def test_nfe_batch_reuses_workbook_and_preserves_order_and_document_results(client, tenants, owner, monkeypatch):
    import io
    import json
    from threading import Barrier

    import openpyxl

    from app import nfe
    from app.demo import DEMO_XML_VALID

    a, b = tenants
    company_id = client.get("/api/v1/auth/me", headers=a).json()["company_id"]
    enabled = client.put(f"/api/v1/platform/companies/{company_id}/modules", headers=owner,
                         json={"enabled_modules": {"nfe_validator": True}})
    assert enabled.status_code == 200

    def upload(name, data, headers=a):
        res = client.post("/api/v1/documents", headers=headers, files={"file": (name, data)})
        assert res.status_code == 201, res.text
        return res.json()["id"]

    xml = upload("nfe.xml", DEMO_XML_VALID.encode())
    first = upload("danfe-1.txt", b"DANFE ficticio 1")
    second = upload("danfe-2.txt", b"DANFE ficticio 2")
    foreign = upload("nfe-outra-empresa.xml", DEMO_XML_VALID.encode(), b)
    empty = upload("nfe-sem-texto.txt", b"   ")

    invoice = nfe.parse_nfe_xml(DEMO_XML_VALID)
    other_cnpj = "44555666000181"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Chamados"
    ws.append(["Cabeçalho"])
    for cnpj, month, total in [(invoice["emitter_cnpj"], "02", 10), (invoice["emitter_cnpj"], "03", 20),
                               (other_cnpj, "02", 90)]:
        ws.append([None, f"2026-{month}-10", *([None] * 7), 1, "PEC", "Peça", total, total,
                   None, None, None, "Aguardando NF", cnpj])
    buf = io.BytesIO()
    wb.save(buf)
    workbook_id = upload("controle.xlsx", buf.getvalue())

    model_calls = Barrier(2, timeout=5)

    def fake_model(system, messages):
        number = messages[0]["content"].split()[-1]
        assert number in {"1", "2"}
        model_calls.wait()
        return json.dumps({
            **invoice,
            "nf_number": number,
            "emitter_cnpj": invoice["emitter_cnpj"] if number == "1" else other_cnpj,
            "complementary_info": "02/2026",
        })

    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", fake_model)
    with patch.object(openpyxl, "load_workbook", wraps=openpyxl.load_workbook) as load_workbook:
        response = client.post("/api/v1/nfe/validate-batch", headers=a, json={
            "nfe_document_ids": [second, foreign, xml, empty, first, second],
            "workbook_document_id": workbook_id,
        })

    assert response.status_code == 200, response.text
    load_workbook.assert_called_once()
    batch = response.json()
    assert batch["summary"]["total"] == 5
    assert batch["summary"]["failed"] == 2
    items = batch["items"]
    assert [item["document_id"] for item in items] == [second, foreign, xml, empty, first]
    assert items[1]["error_detail"] == "Documento não encontrado nesta empresa."
    assert "não possui texto extraído" in items[3]["error_detail"]
    for item, number, total in [(items[0], "2", 90), (items[4], "1", 10)]:
        assert item["nf_number"] == number
        assert item["result"]["summary"]["months_checked"] == ["2026-02"]
        assert item["result"]["summary"]["expected_products_total"] == total
    assert items[2]["nf_number"] == invoice["nf_number"]


def test_alerts_config_ssrf_demo_test_nfe_and_process_dedup(client, tenants, owner, monkeypatch):
    from datetime import date, timedelta
    import httpx
    from app import alerts as alerts_mod
    from app.config import settings

    a, _b = tenants

    # 1. Modo demo não pode alterar nem disparar alertas
    demo_r = client.post("/api/v1/auth/demo-login")
    assert demo_r.status_code == 200
    demo_h = {"Authorization": f"Bearer {demo_r.json()['access_token']}"}
    assert client.put("/api/v1/alerts/config", headers=demo_h, json={"enabled": True}).status_code == 403
    assert client.post("/api/v1/alerts/test", headers=demo_h).status_code == 403

    # 2. Proteção SSRF em produção (allow_private_webhooks=False) bloqueia IP privado/loopback
    monkeypatch.setattr(settings, "allow_private_webhooks", False)
    ssrf = client.put(
        "/api/v1/alerts/config",
        headers=a,
        json={
            "enabled": True,
            "email_enabled": False,
            "whatsapp_enabled": True,
            "whatsapp_provider": "webhook",
            "whatsapp_url": "http://127.0.0.1:9999/hook",
        },
    )
    assert ssrf.status_code == 422, ssrf.text
    monkeypatch.setattr(settings, "allow_private_webhooks", True)

    # 3. Salva configuração válida (E-mail + WhatsApp Evolution) e envia alerta de teste com mocks
    sent_emails: list[tuple[str, str, str]] = []
    sent_whatsapp: list[tuple[str, dict, dict]] = []

    monkeypatch.setattr(settings, "smtp_host", "smtp.teste.local")
    monkeypatch.setattr(settings, "smtp_from", "alertas@smartflow.teste")
    monkeypatch.setattr(alerts_mod, "send_email", lambda to, subj, body, html=None: (sent_emails.append((to, subj, body)) or True))

    class FakeResp:
        status_code = 200
        text = '{"ok": true}'

    def fake_post(url, json=None, headers=None, timeout=10, follow_redirects=False):
        sent_whatsapp.append((url, json or {}, headers or {}))
        return FakeResp()

    monkeypatch.setattr(httpx, "post", fake_post)

    put_r = client.put(
        "/api/v1/alerts/config",
        headers=a,
        json={
            "enabled": True,
            "email_enabled": True,
            "email_recipients": "fiscal@empresa.com, ops@empresa.com",
            "whatsapp_enabled": True,
            "whatsapp_provider": "evolution",
            "whatsapp_url": "https://api.whatsapp.teste/message/sendText",
            "whatsapp_phone": "5511999999999",
            "whatsapp_token": "tok-evo-123",
            "notify_nfe_divergence": True,
            "notify_process_overdue": True,
            "notify_process_due_soon": True,
            "due_soon_days": 3,
        },
    )
    assert put_r.status_code == 200, put_r.text
    assert put_r.json()["has_whatsapp_token"] is True
    assert "tok-evo-123" not in put_r.text

    test_r = client.post("/api/v1/alerts/test", headers=a)
    assert test_r.status_code == 200, test_r.text
    assert test_r.json()["sent"] == 3  # 2 e-mails + 1 WhatsApp
    assert test_r.json()["failed"] == 0
    assert len(sent_emails) == 2
    assert len(sent_whatsapp) == 1
    assert sent_whatsapp[0][2].get("apikey") == "tok-evo-123"

    # 4. Divergência de NF-e dispara alerta e NÃO trava a validação mesmo se o WhatsApp falhar
    comp_a = client.get("/api/v1/auth/me", headers=a).json()["company_id"]
    en = client.put(
        f"/api/v1/platform/companies/{comp_a}/modules",
        headers=owner,
        json={
            "enabled_modules": {"nfe_validator": True},
            "nfe_config": {"recipient_cnpj": "11222333000181", "allowed_ncms": ["84189900"], "require_fob": True},
        },
    )
    assert en.status_code == 200

    def failing_post(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "post", failing_post)
    xml_bad = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00"><NFe><infNFe Id="NFe35261222333444000181550010000008881000008881" versao="4.00">
<ide><nNF>888</nNF><serie>1</serie><dhEmi>2026-12-10T10:00:00-03:00</dhEmi><natOp>Venda</natOp></ide>
<emit><CNPJ>22333444000181</CNPJ><xNome>Fornecedor Divergente</xNome><enderEmit><UF>SP</UF></enderEmit></emit>
<dest><CNPJ>11222333000181</CNPJ><xNome>Dest</xNome></dest>
<det nItem="1"><prod><cProd>P1</cProd><xProd>Item</xProd><NCM>99999999</NCM><CFOP>5949</CFOP><qCom>1</qCom><vUnCom>100.00</vUnCom><vProd>100.00</vProd></prod></det>
<total><ICMSTot><vProd>100.00</vProd><vNF>100.00</vNF></ICMSTot></total>
<transp><modFrete>0</modFrete></transp>
</infNFe></NFe></nfeProc>"""
    up = client.post("/api/v1/documents", headers=a, files={"file": ("nf_888.xml", xml_bad.encode(), "application/xml")})
    assert up.status_code == 201
    val = client.post("/api/v1/nfe/validate", headers=a, json={"nfe_document_id": up.json()["id"]})
    assert val.status_code == 200
    assert val.json()["decision"] != "LIBERAR"
    logs_after_nfe = client.get("/api/v1/alerts/logs", headers=a).json()
    assert any(l["event_type"] == "nfe_divergence" and l["channel"] == "email" and l["status"] == "sent" for l in logs_after_nfe)
    assert any(l["event_type"] == "nfe_divergence" and l["channel"] == "whatsapp" and l["status"] == "failed" for l in logs_after_nfe)

    # 5. Agendador de prazos (vencido + próximo do vencimento) sem duplicar alertas
    monkeypatch.setattr(httpx, "post", fake_post)
    today = date(2026, 12, 19)
    p1 = client.post("/api/v1/processes", headers=a, json={"title": "Conferir NF vencida", "priority": "high", "due_date": (today - timedelta(days=2)).isoformat()})
    p2 = client.post("/api/v1/processes", headers=a, json={"title": "Fechar lote fiscal", "priority": "medium", "due_date": (today + timedelta(days=1)).isoformat()})
    p3 = client.post("/api/v1/processes", headers=a, json={"title": "Já concluído", "status": "done", "priority": "low", "due_date": (today - timedelta(days=5)).isoformat()})
    assert p1.status_code == 201 and p2.status_code == 201 and p3.status_code == 201

    first_run = alerts_mod.check_due_process_alerts(today=today)
    assert first_run == 6  # 2 processos * (2 e-mails + 1 WhatsApp)
    second_run = alerts_mod.check_due_process_alerts(today=today)
    assert second_run == 0  # Sem duplicação para o mesmo processo/prazo!


def test_asaas_billing_checkout_and_webhook_lifecycle(client, tenants, monkeypatch):
    import httpx
    from app.config import settings

    a, _b = tenants
    comp_a = client.get("/api/v1/auth/me", headers=a).json()["company_id"]

    monkeypatch.setattr(settings, "asaas_api_key", "$aact_sandbox_test_key")
    monkeypatch.setattr(settings, "asaas_environment", "sandbox")
    monkeypatch.setattr(settings, "asaas_webhook_token", "wh_asaas_secret_token")
    monkeypatch.setattr(settings, "asaas_price_pro_brl", 199.0)
    monkeypatch.setattr(settings, "asaas_price_enterprise_brl", 699.0)

    # 1. Status expõe Asaas configurado em sandbox com valores em BRL
    st = client.get("/api/v1/billing/status", headers=a)
    assert st.status_code == 200
    body = st.json()
    assert body["asaas"]["configured"] is True
    assert body["asaas"]["environment"] == "sandbox"
    assert body["asaas"]["prices_brl"]["pro"] == 199.0

    # 2. Modo demo não pode iniciar checkout Asaas
    demo_r = client.post("/api/v1/auth/demo-login")
    demo_h = {"Authorization": f"Bearer {demo_r.json()['access_token']}"}
    assert client.post("/api/v1/billing/asaas/checkout", headers=demo_h, json={"plan": "pro"}).status_code == 403

    # 3. Checkout Asaas cria cliente, assinatura recorrente e retorna link da fatura
    calls: list[tuple[str, str, dict | None]] = []

    class FakeAsaasResp:
        def __init__(self, data):
            self._data = data
            self.status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return self._data

    def fake_request(method, url, json=None, params=None, headers=None, timeout=20):
        assert headers and headers.get("access_token") == "$aact_sandbox_test_key"
        assert "api-sandbox.asaas.com/v3" in url
        calls.append((method, url, json))
        if method == "POST" and url.endswith("/customers"):
            return FakeAsaasResp({"id": "cus_asaas_001"})
        if method == "POST" and url.endswith("/subscriptions"):
            return FakeAsaasResp({"id": "sub_asaas_001"})
        if method == "GET" and url.endswith("/subscriptions/sub_asaas_001/payments"):
            return FakeAsaasResp({"data": [{"id": "pay_asaas_001", "invoiceUrl": "https://sandbox.asaas.com/i/pay_asaas_001"}]})
        raise AssertionError(f"Unexpected Asaas call: {method} {url}")

    monkeypatch.setattr(httpx, "request", fake_request)

    chk = client.post(
        "/api/v1/billing/asaas/checkout",
        headers=a,
        json={"plan": "pro", "billing_type": "PIX", "cpf_cnpj": "11.222.333/0001-81"},
    )
    assert chk.status_code == 200, chk.text
    chk_data = chk.json()
    assert chk_data["checkout_url"] == "https://sandbox.asaas.com/i/pay_asaas_001"
    assert chk_data["subscription_id"] == "sub_asaas_001"
    assert chk_data["value_brl"] == 199.0
    assert len(calls) == 3

    # 4. Webhook Asaas rejeita token inválido (401)
    bad_wh = client.post(
        "/api/v1/billing/asaas/webhook",
        headers={"asaas-access-token": "wrong"},
        json={"event": "PAYMENT_CONFIRMED"},
    )
    assert bad_wh.status_code == 401

    # 5. Webhook PAYMENT_CONFIRMED ativa o plano pro e grava billing_provider=asaas
    ok_wh = client.post(
        "/api/v1/billing/asaas/webhook",
        headers={"asaas-access-token": "wh_asaas_secret_token"},
        json={
            "event": "PAYMENT_CONFIRMED",
            "payment": {
                "id": "pay_asaas_001",
                "customer": "cus_asaas_001",
                "subscription": "sub_asaas_001",
                "billingType": "PIX",
                "dueDate": "2026-12-20",
                "externalReference": f"company:{comp_a}:plan:pro",
            },
        },
    )
    assert ok_wh.status_code == 200
    sub_now = client.get("/api/v1/company/subscription", headers=a).json()
    assert sub_now["plan"] == "pro"
    assert sub_now["status"] == "active"
    assert sub_now["billing_provider"] == "asaas"

    # 6. Webhook PAYMENT_OVERDUE marca como past_due
    ov_wh = client.post(
        "/api/v1/billing/asaas/webhook",
        headers={"asaas-access-token": "wh_asaas_secret_token"},
        json={"event": "PAYMENT_OVERDUE", "payment": {"id": "pay_asaas_002", "subscription": "sub_asaas_001"}},
    )
    assert ov_wh.status_code == 200
    assert client.get("/api/v1/company/subscription", headers=a).json()["status"] == "past_due"

    # 7. Webhook SUBSCRIPTION_DELETED faz downgrade para free
    del_wh = client.post(
        "/api/v1/billing/asaas/webhook",
        headers={"asaas-access-token": "wh_asaas_secret_token"},
        json={"event": "SUBSCRIPTION_DELETED", "subscription": {"id": "sub_asaas_001", "customer": "cus_asaas_001"}},
    )
    assert del_wh.status_code == 200
    sub_end = client.get("/api/v1/company/subscription", headers=a).json()
    assert sub_end["plan"] == "free"
    assert sub_end["status"] == "active"












