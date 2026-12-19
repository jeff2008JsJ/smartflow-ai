import re
from html import escape
from typing import Literal
from urllib.parse import quote, urlencode

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.alerts import parse_email_list
from app.company_modules import get_company_config
from app.config import settings
from app.database import get_db
from app.deps import audit, current_user, require_role
from app.mailer import send_email
from app.models import CarrierPickup, Document, NfeEmailReply, NfeValidation, User

router = APIRouter(prefix="/api/v1/nfe/validations", tags=["Validação de NF-e"])

ReplyAction = Literal["correction", "approval"]
FISCAL_FIELDS = {
    "Quantidade de Volumes", "Confronto de Itens (Planilha de Controle)",
    "Valor Total dos Produtos", "Valor Total da NF",
}
FISCAL_NOTICE_TITLE = "Atenção fiscal — Ajuste SINIEF 07/2005"
FISCAL_NOTICE = (
    "A Carta de Correção Eletrônica (CC-e) não pode alterar valores da operação, preço unitário, "
    "quantidades, base de cálculo, alíquotas ou valores de impostos. Se a NF-e já foi autorizada, "
    "essas alterações exigem cancelamento e reemissão, observadas as regras e os prazos aplicáveis. "
    "Se ainda não foi autorizada, ajuste o documento antes da emissão."
)
TABLE_COLUMNS = ("#", "Item / Campo", "Como está na NF", "Correção solicitada")
TABLE_CELL_STYLE = "border:1px solid #cbd5e1;padding:8px;text-align:left;vertical-align:top;"


def record_validation(db: Session, doc: Document, result: dict, nfe: dict) -> NfeValidation:
    row = NfeValidation(company_id=doc.company_id, document_id=doc.id, filename=doc.original_name,
                        result=dict(result), pickup_data={key: nfe.get(key) for key in (
                            "nf_number", "emitter_name", "recipient_name", "carrier_name", "carrier_cnpj",
                            "volumes_qty", "gross_weight", "pickup_address", "pickup_phone", "delivery_address",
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
    summary = row.result["summary"]
    protocol = summary.get("sefaz_protocol")
    needs_backfill = "sefaz_protocol" not in summary or (protocol and "environment" not in protocol)
    if needs_backfill and row.document_id is not None:
        from app.nfe import parse_nfe_xml

        document = db.get(Document, row.document_id)
        if document and document.company_id == company_id and document.original_name.lower().endswith(".xml"):
            parsed = parse_nfe_xml(document.extracted_text or "")
            if parsed and (not protocol or parsed["sefaz_protocol"]):
                row.result = {**row.result, "summary": {**summary, "sefaz_protocol": parsed["sefaz_protocol"]}}
                row.pickup_data = {**row.pickup_data, **{
                    key: parsed.get(key) for key in ("pickup_address", "pickup_phone", "delivery_address")
                }}
                db.commit()
                if lock:
                    row = db.scalar(query.with_for_update())
                    if not row:
                        raise HTTPException(404, "Validação não encontrada.")
    return row


def email_recipients(raw: str) -> list[str]:
    try:
        return [validate_email(address, check_deliverability=False).normalized for address in parse_email_list(raw)]
    except EmailNotValidError as exc:
        raise HTTPException(422, "Confira os endereços de e-mail configurados.") from exc


def deliver(recipients: list[str], subject: str, body: str, html_body: str | None = None, *,
            demo: bool, reply_to: str | None = None) -> tuple[str, str | None]:
    smtp_options = {"reply_to": reply_to} if reply_to else {}
    failed = [to for to in recipients if demo or not send_email(to, subject, body, html_body, **smtp_options)]
    if not failed:
        return "sent", None
    delivery = "partial" if len(failed) < len(recipients) else "manual" if demo or not settings.smtp_configured else "failed"
    return delivery, email_link(failed, subject, body)


def email_link(recipients: list[str], subject: str, body: str) -> str | None:
    if not recipients:
        return None
    query = urlencode({"subject": subject, "body": body}, quote_via=quote)
    return f"mailto:{','.join(quote(to, safe='@') for to in recipients)}?{query}"


def html_text(value: str) -> str:
    return "<br>".join(escape(line) for line in value.splitlines())


def render_template(template: str, variables: dict[str, str]) -> str:
    return re.sub(r"\{([a-z_]+)\}", lambda match: variables.get(match[1], match[0]), template)


def email_html(parts: list[str]) -> str:
    return ('<html lang="pt-BR"><body><div style="font-family:Arial,sans-serif;'
            'font-size:15px;line-height:1.45;color:#172033;">' + "".join(parts) + "</div></body></html>")


def formatted_template(text: str) -> list[str]:
    parts = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        lines = paragraph.splitlines()
        bullets = []
        if not lines:
            continue
        while lines and lines[-1].startswith("- "):
            bullets.append(lines.pop()[2:])
        if lines:
            paragraph = html_text("\n".join(lines))
            parts.append(f'<p style="margin:0 0 12px;">{paragraph}</p>')
        if bullets:
            parts.append('<ul style="margin:0 0 16px;padding-left:24px;">'
                         + "".join(f"<li>{escape(item)}</li>" for item in reversed(bullets)) + "</ul>")
    return parts


def divergence_table(divergences: list[dict]) -> str:
    headings = "".join(f'<th scope="col" style="{TABLE_CELL_STYLE}background-color:#eaf0f6;">{label}</th>'
                       for label in TABLE_COLUMNS)
    rows = "".join(
        "<tr>" + "".join(f'<td style="{TABLE_CELL_STYLE}">{cell}</td>' for cell in (
            str(number), f"<strong>{html_text(check['field'])}</strong><br>{html_text(check['message'])}",
            html_text(check["found"]), html_text(check["expected"]),
        )) + "</tr>"
        for number, check in enumerate(divergences, 1)
    )
    if not rows:
        rows = f'<tr><td colspan="4" style="{TABLE_CELL_STYLE}">Nenhuma divergência registrada.</td></tr>'
    return (f'<table width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;font-size:14px;"><thead><tr>{headings}</tr></thead>'
            f'<tbody>{rows}</tbody></table>')


def render_reply(row: NfeValidation, action: ReplyAction, cfg: dict, company_name: str) -> dict:
    summary = row.result["summary"]
    divergences = [check for check in row.result["checks"] if check["status"] == "error"]
    divergence_list = "\n".join(
        f"{number}. {check['field']}: {check['message']} "
        f"(Encontrado: {check['found']}; esperado: {check['expected']})"
        for number, check in enumerate(divergences, 1)
    )
    variables = {
        "nf_number": str(summary.get("nf_number") or row.filename),
        "partner": str(summary.get("sta_name") or summary.get("emitter_name") or cfg["partner_label"]),
        "company": company_name,
        "divergences": divergence_list,
    }

    def render(template: str) -> str:
        return render_template(template, variables)

    subject = " ".join(render(cfg[f"{action}_subject"]).split())[:240]
    template = cfg[f"{action}_body"]
    text_parts, html_parts = [], []

    def add_paragraph(text: str) -> None:
        if text.strip():
            text_parts.append(text.strip())
            html_parts.append(f'<p style="margin:0 0 16px;">{html_text(text.strip())}</p>')

    correction = action == "correction"
    requires_reissue_notice = correction and any(
        check["field"] in FISCAL_FIELDS or re.match(r"^(IPI|ICMS)(?:\s|$)", check["field"])
        for check in divergences
    )
    if correction:
        header = (f"NF-e nº {summary.get('nf_number') or 'Não informado'}\n"
                  f"Arquivo: {row.filename}\nDivergências: {len(divergences)}")
        text_parts.append(header)
        html_parts.append(f'<p style="background-color:#eaf0f6;padding:12px;margin:0 0 16px;">{html_text(header)}</p>')

        before, _, after = template.partition("{divergences}")
        add_paragraph(render(before))
        text_parts.append(divergence_list or "Nenhuma divergência registrada.")
        html_parts.append(divergence_table(divergences))
        if requires_reissue_notice:
            text_parts.append(f"{FISCAL_NOTICE_TITLE}\n{FISCAL_NOTICE}")
            html_parts.append(f'<p style="background-color:#fff4d6;border:1px solid #d6a550;padding:12px;margin:16px 0;">'
                              f'<strong>{FISCAL_NOTICE_TITLE}</strong><br>{FISCAL_NOTICE}</p>')

        guidelines = [line.strip() for line in cfg["correction_guidelines"].splitlines() if line.strip()]
        if len(guidelines) > 1:
            guidelines = [re.sub(r"^(?:[-*•]\s*|\d+[.)]\s+)", "", line) for line in guidelines]
            text_parts.append("Orientações para correção\n" + "\n".join(f"• {line}" for line in guidelines))
            html_parts.append('<p style="margin:16px 0 0;"><strong>Orientações para correção</strong></p>'
                              '<ul style="margin:4px 0 16px;padding-left:24px;">'
                              + "".join(f"<li>{escape(line)}</li>" for line in guidelines) + "</ul>")
        elif guidelines:
            add_paragraph(f"Orientações para correção\n{guidelines[0]}")
        add_paragraph(render(after.replace("{divergences}", "")))
    else:
        body = render(template).strip()
        text_parts.append(body)
        html_parts.extend(formatted_template(body))
    add_paragraph(cfg["email_signature"])

    return {
        "subject": subject,
        "text_body": "\n\n".join(text_parts),
        "html_body": email_html(html_parts),
        "requires_reissue_notice": requires_reissue_notice,
        "divergence_count": len(divergences),
    }


def check_reply_action(row: NfeValidation, action: ReplyAction) -> None:
    protocol = row.result["summary"].get("sefaz_protocol")
    if action == "approval" and protocol and protocol.get("environment") != "homologation":
        if protocol.get("source") == "danfe":
            raise HTTPException(409, "A NF-e já foi emitida na SEFAZ, conforme o protocolo informado no DANFE.")
        raise HTTPException(409, "A NF-e já foi emitida na SEFAZ, conforme o protocolo informado no XML.")
    if (action == "approval") != (row.result["decision"] == "LIBERAR"):
        raise HTTPException(409, "A ação não é compatível com o resultado da validação.")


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


def delete_validations(db: Session, company_id: int, validation_id: int | None = None) -> None:
    scope = NfeValidation.company_id == company_id
    if validation_id is not None:
        scope = scope & (NfeValidation.id == validation_id)
    ids = select(NfeValidation.id).where(scope)
    db.execute(delete(NfeEmailReply).where(NfeEmailReply.company_id == company_id,
                                          NfeEmailReply.validation_id.in_(ids)))
    db.execute(update(CarrierPickup).where(CarrierPickup.company_id == company_id,
                                          CarrierPickup.validation_id.in_(ids)).values(validation_id=None))
    result = db.execute(delete(NfeValidation).where(scope))
    if validation_id is not None and not result.rowcount:
        raise HTTPException(404, "Validação não encontrada.")


@router.delete("/history", status_code=204)
def clear_history(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    module_config(db, user)
    delete_validations(db, user.company_id)
    audit(db, user, "nfe.history_cleared")
    db.commit()


@router.delete("/{validation_id}", status_code=204)
def delete_validation(validation_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    module_config(db, user)
    delete_validations(db, user.company_id, validation_id)
    audit(db, user, "nfe.validation_deleted", str(validation_id))
    db.commit()


@router.get("/{validation_id}")
def validation_detail(validation_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    module_config(db, user)
    row = get_validation(db, user.company_id, validation_id)
    replies = db.scalars(select(NfeEmailReply).where(
        NfeEmailReply.validation_id == row.id, NfeEmailReply.company_id == user.company_id,
    ).order_by(NfeEmailReply.id.desc()))
    return {**serialize_validation(row), "replies": [reply_view(reply) for reply in replies]}


@router.get("/{validation_id}/reply/{action}/preview")
def reply_preview(validation_id: int, action: ReplyAction,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = module_config(db, user)
    row = get_validation(db, user.company_id, validation_id)
    check_reply_action(row, action)
    message = render_reply(row, action, cfg, user.company.name)
    recipients = email_recipients(cfg["reply_recipients"]) if action == "approval" else []
    return {**message, "mailto": email_link(recipients, message["subject"], message["text_body"])}


@router.post("/{validation_id}/reply/{action}")
def reply_to_issuer(validation_id: int, action: ReplyAction,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.demo import is_demo_user

    cfg = module_config(db, user)
    row = get_validation(db, user.company_id, validation_id, lock=True)
    check_reply_action(row, action)
    if row.status != "pending":
        raise HTTPException(409, "O e-mail desta validação já foi enviado.")

    recipients = email_recipients(cfg["reply_recipients"])
    if not recipients:
        raise HTTPException(422, "Configure os destinatários em Configurações > Módulos.")
    message = render_reply(row, action, cfg, user.company.name)
    subject, body = message["subject"], message["text_body"]
    reply_to = (cfg["reply_to"] or user.email) if action == "approval" else None
    delivery, mailto = deliver(recipients, subject, body, message["html_body"], demo=is_demo_user(user), reply_to=reply_to)
    reply = NfeEmailReply(company_id=user.company_id, validation_id=row.id, action=action,
                          recipients=recipients, subject=subject, body=body, delivery=delivery)
    db.add(reply)
    if delivery == "sent":
        row.status = "released" if action == "approval" else "correction_sent"
    audit(db, user, f"nfe.reply.{action}", f"{row.id}: {delivery}")
    db.flush()
    response = {"reply": reply_view(reply), "reply_status": row.status, "mailto": mailto}
    db.commit()
    return response
