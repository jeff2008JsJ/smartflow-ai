import csv
import io

import pytest
from openpyxl import load_workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app import nfe
from app.danfe import parse_danfe_layout
from app.models import Document


def _layout(*, protocol="999990000000099 14/02/2028 10:11:12"):
    def row(*cells):
        return "".join(cell.ljust(40) for cell in cells).rstrip()

    return "\n".join([
        "DANFE  Nº 000.000.987  SÉRIE 003",
        "IDENTIFICAÇÃO DO EMITENTE",
        "Oficina Fictícia Alfa",
        f"{'NATUREZA DE OPERAÇÃO':40}PROTOCOLO DE AUTORIZAÇÃO DE USO",
        row("Retorno em garantia", protocol),
        "CNPJ / CPF",
        "00.000.000/0001-91",
        "3528 0200 0000 0000 0191 5500 3000 0009 8710 0000 9870",
        "DESTINATÁRIO / REMETENTE",
        row("NOME / RAZÃO SOCIAL", "CNPJ / CPF", "DATA DA EMISSÃO"),
        row("Comprador Fictício Beta", "00.000.000/0002-72", "14/02/2028"),
        "CÁLCULO DO IMPOSTO",
        row("BASE DE CÁLCULO DO ICMS", "VALOR DO ICMS", "VALOR DO ICMS SUBST.", "VALOR TOTAL DOS PRODUTOS"),
        row("0,00", "0,00", "3,00", "20,00"),
        row("VALOR DO IPI", "VALOR TOTAL DA NOTA"),
        row("1,25", "21,25"),
        "TRANSPORTADOR / VOLUMES TRANSPORTADOS",
        row("RAZÃO SOCIAL", "FRETE POR CONTA", "CNPJ / CPF"),
        row("Transportadora Fictícia Gama", "1 - DESTINATARIO", "00.000.000/0003-53"),
        row("QUANTIDADE", "PESO BRUTO (Kg)", "PESO LÍQUIDO (Kg)"),
        row("2", "4,500", "4,250"),
        "DADOS DO PRODUTO / SERVIÇOS",
        "CÓDIGO DO    DESCRIÇÃO DO PRODUTO      NCM / SH  CST  CFOP  UN  QUANT.  VALOR  TOTAL",
        "ABC-4        Peça fictícia             85011019   0900  5949  UN  2,00  5,00  10,00",
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "DADOS ADICIONAIS",
        "INFORMAÇÕES COMPLEMENTARES",
        "Protocolo de autorização interno: 999990000000000",
    ])


def _pdf(text):
    writer = PdfWriter()
    page = writer.add_blank_page(width=1000, height=600)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Courier"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }),
        }),
    })
    stream = DecodedStreamObject()
    commands = ["BT /F1 8 Tf 1 0 0 1 10 570 Tm 14 TL"]
    for line in text.splitlines():
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        commands.append(f"({escaped}) Tj T*")
    stream.set_data("\n".join([*commands, "ET"]).encode("cp1252"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize(("value", "marker", "environment"), [
    ("", "", None),
    ("999990000000099 14/02/2028 10:11:12", "SEM VALOR FISCAL", None),
    ("999990000000099 14/02/2028 10:11:12", "AMBIENTE DE HOMOLOGAÇÃO - SEM VALOR FISCAL", "homologation"),
])
def test_danfe_does_not_mistake_an_internal_number_or_preview_for_authorization(value, marker, environment):
    parsed = parse_danfe_layout(_layout(protocol=value) + "\n" + marker)
    protocol = parsed["sefaz_protocol"]
    assert (protocol["environment"] if protocol else None) == environment


@pytest.mark.parametrize("outcome", ["ok", "disabled", "provider_error", "invalid_json"])
def test_danfe_fills_only_missing_fields(monkeypatch, outcome):
    text = _layout(protocol="").replace("DATA DA EMISSÃO", "EMISSÃO DA NOTA")
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    calls = []

    def model(system, messages):
        calls.append(messages[0]["content"])
        assert "issue_date" in system
        if outcome == "provider_error":
            raise nfe.ProviderError("unavailable")
        if outcome == "invalid_json":
            return "Não é JSON"
        return '{"issue_date":"2028-02-14","nf_number":"1","icms_total":20,"sefaz_protocol":{"number":"123"}}'

    monkeypatch.setattr(type(nfe.settings), "assistant_configured", outcome != "disabled")
    monkeypatch.setattr(nfe, "call_model", model)
    extracted = nfe.extract_nfe_document(doc, _pdf(text))
    assert extracted["nf_number"] == "987"
    assert extracted["icms_total"] == 0
    assert extracted["sefaz_protocol"] is None
    assert bool(calls) == (outcome != "disabled")
    if outcome == "ok":
        result = nfe.validate_nfe_data(extracted)
        assert result["summary"]["issue_date"] == "2028-02-14"
        assert result["summary"]["ai_extracted_fields"] == ["issue_date"]
    else:
        assert extracted["issue_date"] == ""
        assert "ai_extracted_fields" not in extracted


def test_off_pattern_danfe_without_fiscal_sections_uses_ai(monkeypatch):
    text = "DANFE Nº 987\nEmitido em 14/02/2028"
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", lambda *_: '{"nf_number":"1","issue_date":"2028-02-14","items":[null,{"code":"A"}]}')
    result = nfe.extract_nfe_document(doc, _pdf(text))
    assert result["nf_number"] == "987"
    assert result["ai_extracted_fields"] == ["issue_date", "items"]
    assert result["items"] == [{"code": "A"}]


def test_danfe_fallback_uses_ocr_text_even_when_native_pdf_text_exists(monkeypatch):
    doc = Document(stored_name="exemplo.pdf", extracted_text="DANFE OCR: emissão em 14/02/2028", analysis={"ocr": True})
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)

    def model(system, messages):
        assert messages[0]["content"] == doc.extracted_text
        return '{"issue_date":"2028-02-14"}'

    monkeypatch.setattr(nfe, "call_model", model)
    parsed = nfe.extract_nfe_document(doc, _pdf("DANFE Nº 987"))
    assert parsed["nf_number"] == "987"
    assert parsed["issue_date"] == "2028-02-14"


@pytest.mark.parametrize(("label", "field", "value"), [
    ("PESO BRUTO (Kg)", "gross_weight", "4.5"),
    ("FRETE POR CONTA", "freight_mode", '"1 - Destinatário"'),
    ("VALOR DO ICMS", "icms_total", "0"),
])
def test_danfe_fallback_triggers_when_only_a_validation_field_is_missing(monkeypatch, label, field, value):
    text = _layout().replace(label, "ALT".ljust(len(label)), 1)
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)

    def model(system, messages):
        assert field in system.rsplit(": ", 1)[1].split(", ")
        return '{' + f'"{field}":{value}' + '}'

    monkeypatch.setattr(nfe, "call_model", model)
    result = nfe.extract_nfe_document(doc, _pdf(text))
    assert result["ai_extracted_fields"] == [field]


@pytest.mark.parametrize("configured", [False, True])
def test_partial_danfe_keeps_parsed_items_and_checks_unrecognized_rows(monkeypatch, configured):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "ZZ/01 Item fictício 99999999 000 5949 PC 1,00 10,00 10,00",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", configured)

    def model(system, messages):
        assert '"code": "ZZ/01"' in messages[0]["content"]
        return ('{"items":[{"code":"ABC-4","total_value":100},'
                '{"code":"ZZ/01","ncm":"99999999","cst":"000","cfop":"5949","qty":1,"unit_value":10,"total_value":10}]}')

    monkeypatch.setattr(nfe, "call_model", model)
    parsed = nfe.extract_nfe_document(doc, _pdf(text))
    assert parsed["items"][0]["total_value"] == 10
    result = nfe.validate_nfe_data(parsed)
    checks = {check["field"]: check for check in result["checks"]}
    if configured:
        assert [item["code"] for item in parsed["items"]] == ["ABC-4", "ZZ/01"]
        assert result["summary"]["ai_extracted_fields"] == ["items"]
        assert "Leitura dos itens do DANFE" not in checks
        assert "ZZ/01" in checks["NCM dos Itens"]["message"]
    else:
        assert checks["Leitura dos itens do DANFE"]["status"] == "error"


def test_danfe_does_not_clear_pending_item_without_cfop(monkeypatch):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "ZZ/01 Item fictício 85011019 000 5949 PC 1,00 10,00 10,00",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", lambda *_: '{"items":[{"code":"ZZ/01","ncm":"85011019","cst":"000","total_value":10}]}')

    parsed = nfe.extract_nfe_document(doc, _pdf(text))
    assert [item["code"] for item in parsed["items"]] == ["ABC-4"]
    result = nfe.validate_nfe_data(parsed)
    assert any(check["field"] == "Leitura dos itens do DANFE" and check["status"] == "error" for check in result["checks"])


def test_danfe_recovery_matches_the_pending_occurrence_of_a_repeated_code(monkeypatch):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "ABC-4 Item fictício 85011019 000 5949 PC 1,00 10,00 10,00",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", lambda *_: (
        '{"items":['
        '{"code":"ABC-4","ncm":"85011019","cst":"0900","cfop":"5949","qty":2,"unit_value":5,"total_value":10},'
        '{"code":"ABC-4","ncm":"85011019","cst":"000","cfop":"5949","qty":1,"unit_value":10,"total_value":10}]}'
    ))

    result = nfe.extract_nfe_document(doc, _pdf(text))
    assert [(item["code"], item["qty"]) for item in result["items"]] == [("ABC-4", 2), ("ABC-4", 1)]
    assert result["pending_danfe_items"] == []


def test_danfe_recovery_matches_a_wrapped_description(monkeypatch):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "ZZ/01 Item fictício 85011019 000 5949 PC 1,00 10,00 10,00\ncom tampa",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", lambda *_: (
        '{"items":[{"code":"ZZ/01","description":"Item fictício com tampa","ncm":"85011019",'
        '"cst":"000","cfop":"5949","qty":1,"unit_value":10,"total_value":10}]}'
    ))
    result = nfe.extract_nfe_document(doc, _pdf(text))
    assert result["items"][-1]["description"] == "Item fictício com tampa"
    assert result["pending_danfe_items"] == []


@pytest.mark.parametrize("long_description", ["Item fictício com tampa", "Item fictício com tampa azul"])
def test_danfe_recovery_prefers_the_most_specific_pending_description(monkeypatch, long_description):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "ZZ/01 Item fictício 85011019 000 5949 PC 1,00 10,00 10,00\n"
        "ZZ/01 Item fictício com tampa 85011019 000 5949 PC 1,00 10,00 10,00",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", lambda *_: (
        '{"items":['
        f'{{"code":"ZZ/01","description":"{long_description}","ncm":"85011019",'
        '"cst":"000","cfop":"5949","qty":1,"unit_value":10,"total_value":10},'
        '{"code":"ZZ/01","description":"Item fictício","ncm":"85011019",'
        '"cst":"000","cfop":"5949","qty":1,"unit_value":10,"total_value":10}]}'
    ))

    result = nfe.extract_nfe_document(doc, _pdf(text))
    assert [item["description"] for item in result["items"][-2:]] == [long_description, "Item fictício"]
    assert result["pending_danfe_items"] == []


def test_danfe_description_continuation_with_numbers_is_not_a_pending_item(monkeypatch):
    text = _layout().replace("ZZ/01        Item fictício", "Descrição complementar 001 002 003\nZZ/01        Item fictício")
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)

    def unexpected_model(*args):
        pytest.fail("Description continuations must not trigger product recovery")

    monkeypatch.setattr(nfe, "call_model", unexpected_model)
    parsed = nfe.extract_nfe_document(doc, _pdf(text))
    assert [item["code"] for item in parsed["items"]] == ["ABC-4", "ZZ/01"]
    assert parsed["pending_danfe_items"] == []


@pytest.mark.parametrize("unit", ["M²", "M³", "µm"])
def test_danfe_recognizes_compact_items_with_unicode_units(unit):
    text = _layout().replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        f"ZZ/01 Item fictício 85011019 000 5949 {unit} 1,00 10,00 10,00",
    )
    parsed = parse_danfe_layout(text)
    assert [item["code"] for item in parsed["items"]] == ["ABC-4"]
    assert [item["code"] for item in parsed["pending_danfe_items"]] == ["ZZ/01"]


def test_danfe_large_pending_list_does_not_limit_model_to_early_rows(monkeypatch):
    compact_rows = "\n".join(f"P-{index:03} Peça fictícia 85011019 000 5949 UN 1,00 10,00 10,00" for index in range(100))
    text = _layout().replace("DADOS ADICIONAIS", compact_rows + "\nDADOS ADICIONAIS")
    parsed = parse_danfe_layout(text)
    assert len(parsed["pending_danfe_items"]) == 100
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)

    def model(system, messages):
        assert "apenas as linhas indicadas" not in system
        assert "P-099" in messages[0]["content"]
        return ('{"items":[{"code":"P-099","ncm":"85011019","cst":"000",'
                '"cfop":"5949","qty":1,"unit_value":10,"total_value":10}]}')

    monkeypatch.setattr(nfe, "call_model", model)
    result = nfe._fill_danfe_missing(parsed, text)
    assert result["items"][-1]["code"] == "P-099"
    assert len(result["pending_danfe_items"]) == 99


def test_danfe_with_zero_parsed_rows_can_recover_items_beyond_known_hints(monkeypatch):
    text = _layout().replace(
        "ABC-4        Peça fictícia             85011019   0900  5949  UN  2,00  5,00  10,00",
        "ABC-4 Peça fictícia 85011019 0900 5949 UN 2,00 5,00 10,00",
    ).replace(
        "ZZ/01        Item fictício             85011019   000   5949  PC  1,00  10,00  10,00",
        "Item ZZ/01 - R$10,00",
    )
    doc = Document(stored_name="exemplo.pdf", extracted_text=text)
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)

    def model(system, messages):
        assert "apenas as linhas indicadas como pendentes" not in system
        return ('{"items":['
                '{"code":"ABC-4","ncm":"85011019","cst":"0900","cfop":"5949","qty":2,"unit_value":5,"total_value":10},'
                '{"code":"ZZ/01","total_value":10}]}')

    monkeypatch.setattr(nfe, "call_model", model)
    parsed = nfe.extract_nfe_document(doc, _pdf(text))
    assert [item["code"] for item in parsed["items"]] == ["ABC-4", "ZZ/01"]
    assert parsed["pending_danfe_items"] == []
    fiscal = nfe.validate_nfe_data(parsed)
    assert any(check["field"] == "CFOP (SP)" and check["status"] == "error" for check in fiscal["checks"])


def test_danfe_pdf_validator_and_batch_export(client, tenants, owner, monkeypatch):
    headers, _ = tenants
    company_id = client.get("/api/v1/auth/me", headers=headers).json()["company_id"]
    enabled = client.put(f"/api/v1/platform/companies/{company_id}/modules", headers=owner, json={
        "enabled_modules": {"nfe_validator": True},
        "nfe_config": {"recipient_cnpj": "00000000000272", "icms_sp_rate": 18.0, "require_fob": True},
    })
    assert enabled.status_code == 200, enabled.text
    pdf = _pdf(_layout())
    upload = client.post("/api/v1/documents", headers=headers, files={"file": ("danfe-exemplo.pdf", pdf, "application/pdf")})
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]

    def unexpected_model(*args):
        pytest.fail("The supported DANFE layout should not require AI")

    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    monkeypatch.setattr(nfe, "call_model", unexpected_model)
    response = client.post("/api/v1/nfe/validate", headers=headers, json={"nfe_document_id": doc_id})
    assert response.status_code == 200, response.text
    result = response.json()
    expected = {
        "nf_number": "987",
        "series": "003",
        "issue_date": "2028-02-14",
        "emitter_cnpj": "00.000.000/0001-91",
        "emitter_name": "Oficina Fictícia Alfa",
        "ipi_total": 1.25,
        "icms_total": 0.0,
        "invoice_total": 21.25,
        "sefaz_protocol": {
            "number": "999990000000099", "received_at": "2028-02-14T10:11:12",
            "environment": "production", "source": "danfe",
        },
    }
    assert {key: result["summary"][key] for key in expected} == expected
    checks = {check["field"]: check for check in result["checks"]}
    for field in ("CNPJ Emitente", "CNPJ Destinatário", "Natureza de Operação", "Transportadora",
                  "Quantidade de Volumes", "Peso Líquido e Bruto", "NCM dos Itens", "CST / CSOSN", "Frete (FOB)"):
        assert checks[field]["status"] == "ok", checks[field]
    assert checks["Transportadora"]["found"] == "Transportadora Fictícia Gama"
    assert checks["Natureza de Operação"]["found"] == "Retorno em garantia"
    assert [(item["code"], item["ncm"], item["cst"]) for item in result["items_comparison"]] == [
        ("ABC-4", "85011019", "0900"), ("ZZ/01", "85011019", "000"),
    ]
    assert result["decision"] == "CORRIGIR_STA"
    assert "999990000000099 em 14/02/2028 10:11:12" in result["sta_message"]

    batch = client.post("/api/v1/nfe/validate-batch", headers=headers, json={"nfe_document_ids": [doc_id]})
    assert batch.status_code == 200, batch.text
    assert batch.json()["items"][0]["result"]["summary"]["sefaz_protocol"] == result["summary"]["sefaz_protocol"]
    for fmt in ("csv", "xlsx"):
        exported = client.post("/api/v1/nfe/export-batch", headers=headers, json={
            "nfe_document_ids": [doc_id], "format": fmt,
        })
        assert exported.status_code == 200, exported.text
        if fmt == "csv":
            report = next(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig")), delimiter=";"))
        else:
            rows = load_workbook(io.BytesIO(exported.content))["Notas Fiscais"].values
            report = dict(zip(next(rows), next(rows)))
        assert report["Protocolo SEFAZ"] == "999990000000099"
        assert report["Data do Protocolo"] == "2028-02-14T10:11:12"


def test_batch_csv_and_excel_export_the_exact_saved_ai_result(client, tenants, owner, monkeypatch):
    headers, other = tenants
    for company_headers in tenants:
        company_id = client.get("/api/v1/auth/me", headers=company_headers).json()["company_id"]
        response = client.put(f"/api/v1/platform/companies/{company_id}/modules", headers=owner,
                              json={"enabled_modules": {"nfe_validator": True}})
        assert response.status_code == 200
    text = _layout().replace("DATA DA EMISSÃO", "EMISSÃO DA NOTA")
    upload = client.post("/api/v1/documents", headers=headers,
                         files={"file": ("danfe-exemplo.pdf", _pdf(text), "application/pdf")})
    assert upload.status_code == 201, upload.text
    doc_id = upload.json()["id"]
    monkeypatch.setattr(type(nfe.settings), "assistant_configured", True)
    answers = iter(['{"issue_date":"2028-02-14"}', '{"other_expenses":4}'])
    monkeypatch.setattr(nfe, "call_model", lambda *_: next(answers))
    initial, later = [client.post("/api/v1/nfe/validate-batch", headers=headers, json={"nfe_document_ids": [doc_id]}).json()
                      for _ in range(2)]
    saved = initial["items"][0]["result"]
    assert saved["summary"]["ai_extracted_fields"] == ["issue_date"]
    assert later["items"][0]["result"]["summary"]["ai_extracted_fields"] == ["other_expenses"]
    rows = [{"document_id": doc_id, "validation_id": saved["validation_id"]}]
    for fmt in ("csv", "xlsx"):
        response = client.post("/api/v1/nfe/export-batch", headers=headers, json={"rows": rows, "format": fmt})
        assert response.status_code == 200, response.text
        if fmt == "csv":
            report = next(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        else:
            cells = load_workbook(io.BytesIO(response.content))["Notas Fiscais"].values
            report = dict(zip(next(cells), next(cells)))
        assert report["Campos extraídos com IA"] == "issue_date"
        assert report["Emissão"] == "2028-02-14"
    assert client.post("/api/v1/nfe/export-batch", headers=other, json={"rows": rows}).status_code == 404
