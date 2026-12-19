import re
from typing import Literal
from urllib.parse import quote, urlencode

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import parse_email_list
from app.company_modules import get_company_config
from app.config import settings
from app.database import get_db
from app.deps import audit, current_user
from app.mailer import send_email
from app.models import Document, NfeEmailReply, NfeValidation, User

router = APIRouter(prefix="/api/v1/nfe/validations", tags=["Validação de NF-e"])


def record_validation(db: Session, doc: Document, result: dict, nfe: dict) -> NfeValidation:
    row = NfeValidation(company_id=doc.company_id, document_id=doc.id, filename=doc.original_name,
                        result=dict(result), pickup_data={key: nfe.get(key) for key in (
                            "nf_number", "emitter_name", "recipient_name", "carrier_name", "carrier_cnpj",
                            "volumes_qty", "gross_weight",
                        )})
    db.add(row)
    db.flush()
    return row


def module_config(db: Session, user: User) -> dict:
    cfg = get_company_config(db, user.company_id)
    if not cfg["enabled_modules"]["nfe_validator"]:
        raise HTTPException(403, "O módulo Validador NF-e não está ativado para esta empresa.")
    return cfg["nfe_config"]


def serialize_validation(row: NfeValidation) -> dict:
    return {**row.result, "validation_id": row.id, "filename": row.filename, "reply_status": row.status,
            "validated_at": row.created_at}


def get_validation(db: Session, company_id: int, validation_id: int, *, lock: bool = False) -> NfeValidation:
    query = select(NfeValidation).where(NfeValidation.id == validation_id, NfeValidation.company_id == company_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if not row:
        raise HTTPException(404, "Validação não encontrada.")
    return row


def email_recipients(raw: str) -> list[str]:
    try:
        return [validate_email(address, check_deliverability=False).normalized for address in parse_email_list(raw)]
    except EmailNotValidError as exc:
        raise HTTPException(422, "Confira os endereços de e-mail configurados.") from exc


def deliver(recipients: list[str], subject: str, body: str, *, demo: bool) -> tuple[str, str | None]:
    failed = [to for to in recipients if demo or not send_email(to, subject, body)]
    if not failed:
        return "sent", None
    delivery = "partial" if len(failed) < len(recipients) else "manual" if demo or not settings.smtp_configured else "failed"
    query = urlencode({"subject": subject, "body": body}, quote_via=quote)
    return delivery, f"mailto:{','.join(quote(to, safe='@') for to in failed)}?{query}"


def reply_view(row: NfeEmailReply) -> dict:
    return {"id": row.id, "action": row.action, "recipients": row.recipients, "subject": row.subject,
            "delivery": row.delivery, "created_at": row.created_at}


@router.get("")
def recent_validations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    module_config(db, user)
    rows = db.scalars(select(NfeValidation).where(NfeValidation.company_id == user.company_id)
                      .order_by(NfeValidation.id.desc()).limit(30))
    return [{"id": row.id, "filename": row.filename, "created_at": row.created_at, "status": row.status,
             "decision": row.result["decision"]} for row in rows]


@router.get("/{validation_id}")
def validation_detail(validation_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    module_config(db, user)
    row = get_validation(db, user.company_id, validation_id)
    replies = db.scalars(select(NfeEmailReply).where(
        NfeEmailReply.validation_id == row.id, NfeEmailReply.company_id == user.company_id,
    ).order_by(NfeEmailReply.id.desc()))
    return {**serialize_validation(row), "replies": [reply_view(reply) for reply in replies]}


@router.post("/{validation_id}/reply/{action}")
def reply_to_issuer(validation_id: int, action: Literal["correction", "approval"],
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.demo import is_demo_user

    cfg = module_config(db, user)
    row = get_validation(db, user.company_id, validation_id, lock=True)
    approved = row.result["decision"] == "LIBERAR"
    if (action == "approval") != approved:
        raise HTTPException(409, "A ação não é compatível com o resultado da validação.")
    if row.status != "pending":
        raise HTTPException(409, "O e-mail desta validação já foi enviado.")

    recipients = email_recipients(cfg["reply_recipients"])
    if not recipients:
        raise HTTPException(422, "Configure os destinatários em Configurações > Módulos.")
    summary = row.result["summary"]
    variables = {
        "nf_number": str(summary.get("nf_number") or row.filename),
        "partner": str(summary.get("sta_name") or summary.get("emitter_name") or cfg["partner_label"]),
        "company": user.company.name,
        "divergences": "\n".join(f"• {check['field']}: {check['message']} (Encontrado: {check['found']}; esperado: {check['expected']})"
                                 for check in row.result["checks"] if check["status"] == "error"),
    }

    def render(template: str) -> str:
        return re.sub(r"\{([a-z_]+)\}", lambda match: variables.get(match[1], match[0]), template)

    subject = " ".join(render(cfg[f"{action}_subject"]).split())[:240]
    template = cfg[f"{action}_body"]
    body = render(template)
    if action == "correction" and "{divergences}" not in template:
        body += "\n\n" + variables["divergences"]
    delivery, mailto = deliver(recipients, subject, body, demo=is_demo_user(user))
    reply = NfeEmailReply(company_id=user.company_id, validation_id=row.id, action=action,
                          recipients=recipients, subject=subject, body=body, delivery=delivery)
    db.add(reply)
    if delivery == "sent":
        row.status = "released" if approved else "correction_sent"
    audit(db, user, f"nfe.reply.{action}", f"{row.id}: {delivery}")
    db.flush()
    response = {"reply": reply_view(reply), "reply_status": row.status, "mailto": mailto}
    db.commit()
    return response
