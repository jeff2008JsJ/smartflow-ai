from typing import Any
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import CompanyModuleConfig, utcnow

DEFAULT_ENABLED_MODULES: dict[str, bool] = {
    "nfe_validator": False,
    "carrier_pickups": False,
}

NFE_EMAIL_DEFAULTS = {
    "reply_recipients": "",
    "reply_to": "",
    "correction_subject": "Solicitação de correção — NF-e {nf_number}",
    "correction_body": "Olá, {partner},\n\nIdentificamos as divergências abaixo na NF-e {nf_number}. Por favor, corrija e reenvie para conferência:\n\n{divergences}\n\nObrigado,\n{company}",
    "approval_subject": "Autorização para emitir na SEFAZ — NF-e {nf_number}",
    "approval_body": (
        "Olá, {partner},\n\nA prévia da NF-e {nf_number} foi conferida e aprovada. "
        "Você pode emitir a nota fiscal na SEFAZ.\n\nPróximos passos:\n"
        "- Emita a NF-e oficial na SEFAZ.\n"
        "- Responda a este e-mail com o DANFE em PDF e o XML autorizado.\n\nAtenciosamente,\n{company}"
    ),
    "pickup_subject": "Solicitação de coleta — {partner} — NF-e {nf_number}",
    "pickup_body": (
        "Olá, {carrier_contact},\n\nPor gentileza, programem a coleta conforme os dados abaixo:\n"
        "- Remetente: {partner}\n"
        "- Telefone para agendamento: {pickup_phone}\n"
        "- Coleta: {pickup_address}\n"
        "- Entrega: {recipient} — {delivery_address}\n"
        "- NF-e: {nf_number} — Volumes: {volumes} — Peso bruto: {gross_weight}\n\n"
        "Antes da coleta, entrem em contato com o remetente para informar a data prevista. "
        "Após o agendamento, confirmem a data respondendo a este e-mail.\n\nAtenciosamente,\n{company}"
    ),
    "correction_guidelines": "",
    "email_signature": "",
}

LEGACY_APPROVAL_DEFAULTS = {
    "approval_subject": "Emissão autorizada — NF-e {nf_number}",
    "approval_body": "Olá, {partner},\n\nA NF-e {nf_number} foi conferida. A emissão na SEFAZ está autorizada.\n\nObrigado,\n{company}",
}

DEFAULT_NFE_CONFIG: dict[str, Any] = {
    **NFE_EMAIL_DEFAULTS,
    "validator_title": "Validador de NF-e",
    "workbook_label": "Planilha de controle",
    "custom_instructions": "",
    "recipient_cnpj": "",
    "allowed_ncms": [],
    "allowed_csts": [],
    "require_fob": False,
    "ipi_rate": None,
    "icms_sp_rate": None,
    "icms_other_rate": None,
    "require_volumes_weight": True,
    "partner_label": "fornecedor",
    "use_rptg_workbook": False,
}

RPTG_NFE_PRESET: dict[str, Any] = {
    "validator_title": "Validador de NF-e",
    "workbook_label": "Planilha de controle",
    "custom_instructions": "",
    "recipient_cnpj": "",
    "allowed_ncms": ["84189900"],
    "allowed_csts": ["0102", "400", "0900"],
    "require_fob": True,
    "ipi_rate": 15.0,
    "icms_sp_rate": 18.0,
    "icms_other_rate": 12.0,
    "require_volumes_weight": True,
    "partner_label": "fornecedor",
    "use_rptg_workbook": True,
}


def _merge_modules(raw: dict | None) -> dict[str, bool]:
    merged = dict(DEFAULT_ENABLED_MODULES)
    if isinstance(raw, dict):
        for k in DEFAULT_ENABLED_MODULES:
            if k in raw:
                merged[k] = bool(raw[k])
    return merged


def _merge_nfe_config(raw: dict | None) -> dict[str, Any]:
    merged = dict(DEFAULT_NFE_CONFIG)
    if not isinstance(raw, dict):
        return merged
    if "validator_title" in raw and raw["validator_title"] is not None:
        merged["validator_title"] = str(raw["validator_title"]).strip()[:80] or "Validador de NF-e"
    if "workbook_label" in raw and raw["workbook_label"] is not None:
        merged["workbook_label"] = str(raw["workbook_label"]).strip()[:80] or "Planilha de controle"
    if "custom_instructions" in raw and raw["custom_instructions"] is not None:
        merged["custom_instructions"] = str(raw["custom_instructions"]).strip()[:1000]
    if "recipient_cnpj" in raw and raw["recipient_cnpj"] is not None:
        merged["recipient_cnpj"] = str(raw["recipient_cnpj"]).strip()[:30]
    for list_key in ("allowed_ncms", "allowed_csts"):
        if list_key in raw and isinstance(raw[list_key], list):
            merged[list_key] = [str(x).strip() for x in raw[list_key] if str(x).strip()][:50]
    for bool_key in ("require_fob", "require_volumes_weight", "use_rptg_workbook"):
        if bool_key in raw and raw[bool_key] is not None:
            merged[bool_key] = bool(raw[bool_key])
    for num_key in ("ipi_rate", "icms_sp_rate", "icms_other_rate"):
        if num_key in raw:
            val = raw[num_key]
            if val is None or val == "":
                merged[num_key] = None
            else:
                try:
                    num = float(val)
                    merged[num_key] = round(max(0.0, min(100.0, num)), 2)
                except (TypeError, ValueError):
                    merged[num_key] = None
    if "partner_label" in raw and raw["partner_label"]:
        merged["partner_label"] = str(raw["partner_label"]).strip()[:40] or "fornecedor"
    for key, default in NFE_EMAIL_DEFAULTS.items():
        value = raw.get(key)
        if isinstance(value, str) and value != LEGACY_APPROVAL_DEFAULTS.get(key):
            limit = 240 if key.endswith("_subject") else 4000 if key.endswith("_body") else 1000
            merged[key] = value.strip()[:limit] or default
    return merged


def get_company_config(db: Session, company_id: int) -> dict[str, Any]:
    row = db.scalar(select(CompanyModuleConfig).where(CompanyModuleConfig.company_id == company_id))
    return {
        "enabled_modules": _merge_modules(row.enabled_modules if row else None),
        "nfe_config": _merge_nfe_config(row.nfe_config if row else None),
    }


def save_company_config(
    db: Session,
    company_id: int,
    *,
    enabled_modules: dict[str, Any] | None = None,
    nfe_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if nfe_config is not None and "reply_to" in nfe_config:
        value = nfe_config["reply_to"]
        try:
            if not isinstance(value, str):
                raise EmailNotValidError("Invalid Reply-To")
            value = value.strip()
            address = validate_email(value, check_deliverability=False).normalized if value else ""
        except EmailNotValidError as exc:
            raise HTTPException(422, "Informe um único endereço de e-mail válido para receber respostas.") from exc
        nfe_config = {**nfe_config, "reply_to": address}
    row = db.scalar(select(CompanyModuleConfig).where(CompanyModuleConfig.company_id == company_id))
    if not row:
        row = CompanyModuleConfig(
            company_id=company_id,
            enabled_modules=dict(DEFAULT_ENABLED_MODULES),
            nfe_config=dict(DEFAULT_NFE_CONFIG),
        )
        db.add(row)
    if enabled_modules is not None:
        current_mod = _merge_modules(row.enabled_modules)
        current_mod.update({k: bool(v) for k, v in enabled_modules.items() if k in DEFAULT_ENABLED_MODULES})
        row.enabled_modules = current_mod
    if nfe_config is not None:
        current_nfe = _merge_nfe_config(row.nfe_config)
        current_nfe.update(nfe_config)
        row.nfe_config = _merge_nfe_config(current_nfe)
    row.updated_at = utcnow()
    db.flush()
    return {
        "enabled_modules": _merge_modules(row.enabled_modules),
        "nfe_config": _merge_nfe_config(row.nfe_config),
    }
