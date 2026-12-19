"""Alertas automáticos por e-mail e WhatsApp (por empresa), com proteção SSRF e deduplicação de prazos."""

from __future__ import annotations

from datetime import date, timedelta
import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, get_db
from app.demo import is_demo_user
from app.deps import audit, current_user, require_role
from app.mailer import send_email
from app.models import AlertDeliveryLog, Company, CompanyAlertConfig, Process, Subscription, User, utcnow
from app.webhooks import WebhookError, check_destination

router = APIRouter(prefix="/api/v1/alerts", tags=["Alertas (E-mail e WhatsApp)"])
log = logging.getLogger("smartflow.alerts")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AlertConfigIn(BaseModel):
    enabled: bool = False
    email_enabled: bool = True
    email_recipients: str = Field(default="", max_length=1000)
    whatsapp_enabled: bool = False
    whatsapp_provider: Literal["webhook", "whatsapp_cloud", "evolution"] = "webhook"
    whatsapp_url: str = Field(default="", max_length=500)
    whatsapp_phone: str = Field(default="", max_length=40)
    whatsapp_phone_number_id: str = Field(default="", max_length=80)
    whatsapp_token: str | None = Field(default=None, max_length=500)
    notify_nfe_divergence: bool = True
    notify_process_overdue: bool = True
    notify_process_due_soon: bool = True
    notify_pickup_overdue: bool = True
    pickup_sla_hours: int = Field(default=24, ge=1, le=720)
    due_soon_days: int = Field(default=2, ge=1, le=30)


def parse_email_list(raw: str) -> list[str]:
    items = [p.strip().lower() for p in re.split(r"[,;\n]+", raw or "") if p.strip()]
    out: list[str] = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def clean_phone(phone: str) -> str:
    return re.sub(r"\D+", "", phone or "")


def _get_or_create_config(db: Session, company_id: int) -> CompanyAlertConfig:
    row = db.scalar(select(CompanyAlertConfig).where(CompanyAlertConfig.company_id == company_id))
    if not row:
        row = CompanyAlertConfig(company_id=company_id)
        db.add(row)
        db.flush()
    return row


def _serialize_config(row: CompanyAlertConfig) -> dict:
    return {
        "enabled": row.enabled,
        "email_enabled": row.email_enabled,
        "email_recipients": row.email_recipients,
        "whatsapp_enabled": row.whatsapp_enabled,
        "whatsapp_provider": row.whatsapp_provider,
        "whatsapp_url": row.whatsapp_url,
        "whatsapp_phone": row.whatsapp_phone,
        "whatsapp_phone_number_id": row.whatsapp_phone_number_id,
        "has_whatsapp_token": bool(row.whatsapp_token),
        "notify_nfe_divergence": row.notify_nfe_divergence,
        "notify_process_overdue": row.notify_process_overdue,
        "notify_process_due_soon": row.notify_process_due_soon,
        "notify_pickup_overdue": row.notify_pickup_overdue,
        "pickup_sla_hours": row.pickup_sla_hours,
        "due_soon_days": row.due_soon_days,
        "smtp_configured": settings.smtp_configured,
        "allow_private_webhooks": settings.allow_private_webhooks,
    }


def _resolve_whatsapp_url(cfg: CompanyAlertConfig) -> str:
    url = (cfg.whatsapp_url or "").strip()
    if cfg.whatsapp_provider == "whatsapp_cloud" and not url and cfg.whatsapp_phone_number_id:
        pid = re.sub(r"[^0-9A-Za-z_-]", "", cfg.whatsapp_phone_number_id)
        return f"https://graph.facebook.com/v20.0/{pid}/messages"
    return url


def _send_whatsapp(cfg: CompanyAlertConfig, *, event_type: str, subject: str, message: str) -> tuple[bool, str]:
    url = _resolve_whatsapp_url(cfg)
    if not url:
        return False, "URL de WhatsApp não configurada."
    try:
        check_destination(url)
    except WebhookError as exc:
        return False, str(exc)

    phone = clean_phone(cfg.whatsapp_phone)
    headers = {"Content-Type": "application/json", "User-Agent": "SmartFlow-AI-Alerts/1.0"}
    token = (cfg.whatsapp_token or "").strip()
    full_text = f"*{subject}*\n\n{message}" if subject else message

    if cfg.whatsapp_provider == "whatsapp_cloud":
        if not phone:
            return False, "Número de WhatsApp de destino não informado."
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "messaging_product": "whatsapp",
            "to": phone,
            "type": "text",
            "text": {"body": full_text[:4000]},
        }
    elif cfg.whatsapp_provider == "evolution":
        if not phone:
            return False, "Número de WhatsApp de destino não informado."
        if token:
            headers["apikey"] = token
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "number": phone,
            "text": full_text[:4000],
        }
    else:
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "event": event_type,
            "phone": phone,
            "subject": subject,
            "message": message,
            "text": full_text[:4000],
            "company_id": cfg.company_id,
            "sent_at": utcnow().isoformat(),
        }

    try:
        resp = httpx.post(url, json=payload, headers=headers, timeout=10, follow_redirects=False)
        if 200 <= resp.status_code < 300:
            return True, f"HTTP {resp.status_code}"
        return False, f"HTTP {resp.status_code}: {resp.text[:250]}"
    except httpx.HTTPError as exc:
        return False, f"Falha de conexão: {exc.__class__.__name__}"


def dispatch_alert(
    db: Session,
    company_id: int,
    *,
    event_type: str,
    subject: str,
    message: str,
    dedup_key: str = "",
    force: bool = False,
) -> list[AlertDeliveryLog]:
    """Dispara alertas por e-mail e/ou WhatsApp conforme configuração da empresa. Nunca levanta exceção."""
    cfg = db.scalar(select(CompanyAlertConfig).where(CompanyAlertConfig.company_id == company_id))
    if not cfg or (not cfg.enabled and not force):
        return []

    if dedup_key:
        already = db.scalar(
            select(AlertDeliveryLog.id).where(
                AlertDeliveryLog.company_id == company_id,
                AlertDeliveryLog.dedup_key == dedup_key,
                AlertDeliveryLog.status == "sent",
            )
        )
        if already:
            return []

    logs: list[AlertDeliveryLog] = []

    if cfg.email_enabled:
        recipients = parse_email_list(cfg.email_recipients)
        for to in recipients:
            if not settings.smtp_configured:
                entry = AlertDeliveryLog(
                    company_id=company_id,
                    event_type=event_type,
                    dedup_key=dedup_key,
                    channel="email",
                    recipient=to,
                    subject=subject[:240],
                    message=message[:4000],
                    status="failed",
                    detail="SMTP não configurado no servidor.",
                )
            else:
                ok = send_email(to, subject[:240], message)
                entry = AlertDeliveryLog(
                    company_id=company_id,
                    event_type=event_type,
                    dedup_key=dedup_key,
                    channel="email",
                    recipient=to,
                    subject=subject[:240],
                    message=message[:4000],
                    status="sent" if ok else "failed",
                    detail="E-mail enviado via SMTP." if ok else "Falha ao enviar e-mail via SMTP.",
                )
            db.add(entry)
            logs.append(entry)

    if cfg.whatsapp_enabled:
        ok, detail = _send_whatsapp(cfg, event_type=event_type, subject=subject, message=message)
        target = clean_phone(cfg.whatsapp_phone) or (cfg.whatsapp_url or "")[:120]
        entry = AlertDeliveryLog(
            company_id=company_id,
            event_type=event_type,
            dedup_key=dedup_key,
            channel="whatsapp",
            recipient=target[:200],
            subject=subject[:240],
            message=message[:4000],
            status="sent" if ok else "failed",
            detail=detail[:500],
        )
        db.add(entry)
        logs.append(entry)

    if logs:
        db.flush()
    return logs


def notify_nfe_divergence(
    db: Session,
    company_id: int,
    *,
    filename: str,
    nf_number: str,
    emitter: str,
    errors: list[str],
    source: str = "validacao",
) -> None:
    """Envia alerta quando uma NF-e apresenta divergências/erros sem nunca travar a validação ou ingestão."""
    try:
        cfg = db.scalar(select(CompanyAlertConfig).where(CompanyAlertConfig.company_id == company_id))
        if not cfg or not cfg.enabled or not cfg.notify_nfe_divergence:
            return
        nf_label = nf_number or filename
        subject = f"[SmartFlow AI] Divergência na NF-e {nf_label}"
        err_lines = "\n".join(f"- {e}" for e in errors[:8]) or "- Divergência detectada na validação."
        message = (
            f"A NF-e {nf_label} ({filename}) apresentou divergências na etapa de {source}.\n"
            f"Emitente: {emitter or 'Não identificado'}\n\n"
            f"Divergências encontradas:\n{err_lines}"
        )
        dispatch_alert(
            db,
            company_id,
            event_type="nfe_divergence",
            subject=subject,
            message=message,
        )
    except Exception:  # noqa: BLE001 - falha de alerta não deve interromper validação/ingestão
        log.exception("Falha ao disparar alerta de divergência de NF-e para empresa %s", company_id)


def check_due_process_alerts(today: date | None = None) -> int:
    """Verifica processos vencidos e próximos do vencimento para todas as empresas com alertas ativos."""
    ref_day = today or utcnow().date()
    sent_count = 0
    with SessionLocal() as db:
        suspended = select(Subscription.company_id).where(Subscription.status == "suspended")
        configs = db.scalars(
            select(CompanyAlertConfig).where(
                CompanyAlertConfig.enabled.is_(True),
                CompanyAlertConfig.company_id.not_in(suspended),
            )
        ).all()
        for cfg in configs:
            if not (cfg.notify_process_overdue or cfg.notify_process_due_soon):
                continue
            max_due = ref_day + timedelta(days=max(1, min(30, cfg.due_soon_days or 2)))
            procs = db.scalars(
                select(Process).where(
                    Process.company_id == cfg.company_id,
                    Process.status != "done",
                    Process.due_date.is_not(None),
                    Process.due_date <= max_due,
                )
            ).all()
            company = db.get(Company, cfg.company_id)
            company_name = company.name if company else f"Empresa #{cfg.company_id}"
            for proc in procs:
                if proc.due_date is None:
                    continue
                is_overdue = proc.due_date < ref_day
                if is_overdue and not cfg.notify_process_overdue:
                    continue
                if not is_overdue and not cfg.notify_process_due_soon:
                    continue
                kind = "process_overdue" if is_overdue else "process_due_soon"
                dedup_key = f"process:{proc.id}:{kind}:{proc.due_date.isoformat()}"
                if is_overdue:
                    days = (ref_day - proc.due_date).days
                    subject = f"[SmartFlow AI] Processo vencido: {proc.title}"
                    message = (
                        f"Empresa: {company_name}\n"
                        f"Processo: {proc.title}\n"
                        f"Prazo: {proc.due_date.strftime('%d/%m/%Y')} (vencido há {days} dia(s))\n"
                        f"Prioridade: {proc.priority}"
                    )
                else:
                    days = (proc.due_date - ref_day).days
                    when = "vence hoje" if days == 0 else f"vence em {days} dia(s)"
                    subject = f"[SmartFlow AI] Prazo próximo: {proc.title}"
                    message = (
                        f"Empresa: {company_name}\n"
                        f"Processo: {proc.title}\n"
                        f"Prazo: {proc.due_date.strftime('%d/%m/%Y')} ({when})\n"
                        f"Prioridade: {proc.priority}"
                    )
                try:
                    logs = dispatch_alert(
                        db,
                        cfg.company_id,
                        event_type=kind,
                        subject=subject,
                        message=message,
                        dedup_key=dedup_key,
                    )
                    sent_count += sum(1 for item in logs if item.status == "sent")
                except Exception:  # noqa: BLE001
                    log.exception("Falha ao processar alerta de prazo do processo %s", proc.id)
        db.commit()
    return sent_count


@router.get("/config")
def get_alert_config(user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _get_or_create_config(db, user.company_id)
    db.commit()
    return _serialize_config(row)


@router.put("/config")
def update_alert_config(
    payload: AlertConfigIn,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Alteração de alertas desabilitada no modo demonstração.")

    emails = parse_email_list(payload.email_recipients)
    for addr in emails:
        if not EMAIL_RE.match(addr):
            raise HTTPException(status_code=422, detail=f"E-mail inválido nos destinatários: {addr}")

    if payload.whatsapp_enabled:
        url = (payload.whatsapp_url or "").strip()
        if payload.whatsapp_provider == "whatsapp_cloud" and not url and payload.whatsapp_phone_number_id:
            pid = re.sub(r"[^0-9A-Za-z_-]", "", payload.whatsapp_phone_number_id)
            url = f"https://graph.facebook.com/v20.0/{pid}/messages"
        if not url:
            raise HTTPException(status_code=422, detail="Informe a URL do webhook/API de WhatsApp (ou Phone Number ID na Cloud API).")
        try:
            check_destination(url)
        except WebhookError as exc:
            raise HTTPException(status_code=422, detail=f"URL de WhatsApp bloqueada por segurança: {exc}")
        if payload.whatsapp_provider in ("whatsapp_cloud", "evolution") and len(clean_phone(payload.whatsapp_phone)) < 10:
            raise HTTPException(status_code=422, detail="Informe o número de WhatsApp com DDI e DDD (ex.: 5511999999999).")

    row = _get_or_create_config(db, user.company_id)
    row.enabled = payload.enabled
    row.email_enabled = payload.email_enabled
    row.email_recipients = ", ".join(emails)
    row.whatsapp_enabled = payload.whatsapp_enabled
    row.whatsapp_provider = payload.whatsapp_provider
    row.whatsapp_url = payload.whatsapp_url.strip()
    row.whatsapp_phone = payload.whatsapp_phone.strip()
    row.whatsapp_phone_number_id = payload.whatsapp_phone_number_id.strip()
    if payload.whatsapp_token is not None and payload.whatsapp_token != "":
        row.whatsapp_token = payload.whatsapp_token.strip()
    row.notify_nfe_divergence = payload.notify_nfe_divergence
    row.notify_process_overdue = payload.notify_process_overdue
    row.notify_process_due_soon = payload.notify_process_due_soon
    row.notify_pickup_overdue = payload.notify_pickup_overdue
    row.pickup_sla_hours = payload.pickup_sla_hours
    row.due_soon_days = payload.due_soon_days
    row.updated_at = utcnow()
    audit(db, user, "alerts.config_updated", f"enabled={row.enabled} email={row.email_enabled} whatsapp={row.whatsapp_enabled}")
    db.commit()
    db.refresh(row)
    return _serialize_config(row)


@router.post("/test")
def test_alert(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Envio de alertas de teste desabilitado no modo demonstração.")
    cfg = _get_or_create_config(db, user.company_id)
    if not (cfg.email_enabled and parse_email_list(cfg.email_recipients)) and not cfg.whatsapp_enabled:
        raise HTTPException(status_code=400, detail="Configure ao menos um destinatário de e-mail ou canal de WhatsApp antes de testar.")

    logs = dispatch_alert(
        db,
        user.company_id,
        event_type="test",
        subject=f"[SmartFlow AI] Alerta de teste — {user.company.name}",
        message=(
            f"Este é um alerta de teste enviado por {user.name} ({user.email}) "
            f"para validar os canais configurados da empresa {user.company.name}."
        ),
        force=True,
    )
    audit(db, user, "alerts.test_sent", f"{len(logs)} tentativa(s)")
    db.commit()
    return {
        "sent": sum(1 for item in logs if item.status == "sent"),
        "failed": sum(1 for item in logs if item.status == "failed"),
        "deliveries": [
            {
                "id": item.id,
                "channel": item.channel,
                "recipient": item.recipient,
                "status": item.status,
                "detail": item.detail,
            }
            for item in logs
        ],
    }


@router.get("/logs")
def list_alert_logs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AlertDeliveryLog)
        .where(AlertDeliveryLog.company_id == user.company_id)
        .order_by(AlertDeliveryLog.id.desc())
        .limit(50)
    ).all()
    return [
        {
            "id": r.id,
            "event_type": r.event_type,
            "channel": r.channel,
            "recipient": r.recipient,
            "subject": r.subject,
            "status": r.status,
            "detail": r.detail,
            "created_at": r.created_at,
        }
        for r in rows
    ]
