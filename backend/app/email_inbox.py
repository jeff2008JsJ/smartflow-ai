import base64
import email
import imaplib
import ipaddress
import logging
import secrets
import socket
import uuid
from datetime import timedelta
from email.header import decode_header
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.company_modules import get_company_config
from app.config import settings
from app.database import SessionLocal, get_db
from app.deps import audit, current_user, require_role
from app.documents import ALLOWED as DOC_ALLOWED, MAX_TEXT, extract as extract_doc
from app.models import Company, Document, EmailInboxConfig, EmailIngestLog, Subscription, User, utcnow
from app.nfe import (
    _detect_months_from_text,
    _load_workbook_reference,
    extract_nfe_document,
    validate_nfe_data,
)
from app.nfe_replies import record_validation
from app.ocr import IMAGE_MIME_TYPES
from app.plans import enforce_limit
from app.storage import company_dir

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/email-inbox", tags=["E-mail / Outlook"])

INGEST_EXTS = {".pdf", ".xml", ".xlsx", ".xlsm", ".csv", *IMAGE_MIME_TYPES.keys()}
NFE_CANDIDATE_EXTS = {".pdf", ".xml", *IMAGE_MIME_TYPES.keys()}


class EmailInboxConfigUpdate(BaseModel):
    enabled: bool = False
    imap_host: str = Field(default="", max_length=200)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_use_ssl: bool = True
    imap_username: str = Field(default="", max_length=200)
    imap_password: str | None = Field(default=None, max_length=300)
    clear_password: bool = False
    imap_folder: str = Field(default="INBOX", max_length=120)
    subject_filter: str = Field(default="", max_length=120)
    allowed_senders: str = Field(default="", max_length=500)
    poll_interval_minutes: int = Field(default=5, ge=1, le=1440)
    auto_validate_nfe: bool = True
    workbook_document_id: int | None = None


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = []
    for chunk, enc in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _validate_imap_host(host: str) -> None:
    if not host:
        return
    if settings.allow_private_webhooks:
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise HTTPException(status_code=400, detail="Não foi possível resolver o servidor IMAP informado.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise HTTPException(status_code=400, detail="Servidor IMAP em rede privada/local bloqueado em produção.")


def get_or_create_inbox_config(db: Session, company_id: int) -> EmailInboxConfig:
    row = db.scalar(select(EmailInboxConfig).where(EmailInboxConfig.company_id == company_id))
    if row is None:
        row = EmailInboxConfig(
            company_id=company_id,
            webhook_token=secrets.token_urlsafe(32),
        )
        db.add(row)
        db.flush()
    return row


def _serialize_config(row: EmailInboxConfig) -> dict[str, Any]:
    base = settings.public_app_url.rstrip("/")
    return {
        "enabled": row.enabled,
        "imap_host": row.imap_host,
        "imap_port": row.imap_port,
        "imap_use_ssl": row.imap_use_ssl,
        "imap_username": row.imap_username,
        "has_password": bool(row.imap_password),
        "imap_folder": row.imap_folder,
        "subject_filter": row.subject_filter,
        "allowed_senders": row.allowed_senders,
        "poll_interval_minutes": row.poll_interval_minutes,
        "auto_validate_nfe": row.auto_validate_nfe,
        "workbook_document_id": row.workbook_document_id,
        "webhook_url": f"{base}/api/v1/email-inbox/webhook/{row.webhook_token}",
        "last_polled_at": row.last_polled_at.isoformat() if row.last_polled_at else None,
        "last_error": row.last_error,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _serialize_log(row: EmailIngestLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "source": row.source,
        "message_uid": row.message_uid,
        "sender": row.sender,
        "subject": row.subject,
        "attachments_count": row.attachments_count,
        "document_ids": row.document_ids or [],
        "nfe_results": row.nfe_results or [],
        "status": row.status,
        "detail": row.detail,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _matches_filters(cfg: EmailInboxConfig, sender: str, subject: str) -> bool:
    subj_f = (cfg.subject_filter or "").strip().lower()
    if subj_f and subj_f not in (subject or "").lower():
        return False
    senders_f = [s.strip().lower() for s in (cfg.allowed_senders or "").split(",") if s.strip()]
    if senders_f:
        low_sender = (sender or "").lower()
        if not any(allowed in low_sender for allowed in senders_f):
            return False
    return True


def _ingest_message(
    db: Session,
    company: Company,
    cfg: EmailInboxConfig,
    *,
    source: str,
    message_uid: str,
    sender: str,
    subject: str,
    attachments: list[tuple[str, str, bytes]],
) -> EmailIngestLog | None:
    uid = (message_uid or "").strip()[:200]
    if uid:
        exists = db.scalar(
            select(EmailIngestLog.id).where(
                EmailIngestLog.company_id == company.id,
                EmailIngestLog.message_uid == uid,
            )
        )
        if exists:
            return None

    if not _matches_filters(cfg, sender, subject):
        return None

    limit_bytes = settings.max_upload_mb * 1024 * 1024
    company_mod = get_company_config(db, company.id)
    nfe_enabled = bool(company_mod["enabled_modules"].get("nfe_validator")) and bool(cfg.auto_validate_nfe)
    wb_bytes: bytes | None = None
    if nfe_enabled and cfg.workbook_document_id:
        wb_doc = db.get(Document, cfg.workbook_document_id)
        if wb_doc and wb_doc.company_id == company.id:
            wb_path = company_dir(company.id, "documents") / wb_doc.stored_name
            if wb_path.is_file() and wb_path.suffix.lower() in (".xlsx", ".xlsm"):
                wb_bytes = wb_path.read_bytes()

    doc_ids: list[int] = []
    nfe_results: list[dict[str, Any]] = []
    notes: list[str] = []

    for orig_name, content_type, data in attachments:
        clean_name = Path(orig_name or "anexo").name[:255]
        ext = Path(clean_name).suffix.lower()
        if ext not in INGEST_EXTS or ext not in DOC_ALLOWED:
            continue
        if not data or len(data) > limit_bytes:
            notes.append(f"{clean_name}: ignorado por tamanho")
            continue
        try:
            enforce_limit(db, company, "documents")
            enforce_limit(db, company, "storage_mb", len(data) / 1024 / 1024)
        except HTTPException as exc:
            notes.append(f"{clean_name}: {exc.detail}")
            continue

        stored = f"{uuid.uuid4().hex}{ext}"
        path = company_dir(company.id, "documents") / stored
        path.write_bytes(data)

        text, info = extract_doc(ext, data)
        info["words"] = len(text.split())
        info["source"] = f"email:{source}"
        if sender:
            info["email_sender"] = sender[:200]
        if subject:
            info["email_subject"] = subject[:300]

        doc = Document(
            company_id=company.id,
            original_name=clean_name,
            stored_name=stored,
            content_type=(content_type or "")[:120],
            size_bytes=len(data),
            extracted_text=text[:MAX_TEXT],
            analysis=info,
            uploaded_by=None,
        )
        db.add(doc)
        db.flush()
        doc_ids.append(doc.id)

        if nfe_enabled and ext in NFE_CANDIDATE_EXTS and (ext == ".pdf" or doc.extracted_text.strip()):
            try:
                nfe_data = extract_nfe_document(doc, data)
                wb_ref = None
                if wb_bytes:
                    months = _detect_months_from_text(
                        str(nfe_data.get("complementary_info") or "") + "\n" + doc.extracted_text
                    )
                    wb_ref = _load_workbook_reference(wb_bytes, str(nfe_data.get("emitter_cnpj") or ""), months)
                res = validate_nfe_data(nfe_data, workbook_ref=wb_ref, nfe_config=company_mod["nfe_config"])
                row = record_validation(db, doc, res, nfe_data)
                nfe_results.append({
                    "validation_id": row.id,
                    "document_id": doc.id,
                    "filename": clean_name,
                    "decision": res["decision"],
                    "errors_count": res["errors_count"],
                    "warnings_count": res["warnings_count"],
                    "nf_number": res["summary"].get("nf_number", ""),
                    "emitter_name": res["summary"].get("emitter_name", ""),
                    "message": res["sta_message"],
                })
                if res.get("decision") != "LIBERAR" and res.get("errors_count", 0) > 0:
                    from app.alerts import notify_nfe_divergence
                    divs = [f"{c.get('field', 'Campo')}: {c.get('message') or c.get('detail') or ''}" for c in res.get("checks", []) if c.get("status") == "error"]
                    notify_nfe_divergence(
                        db,
                        company.id,
                        filename=clean_name,
                        nf_number=str((res.get("summary") or {}).get("nf_number") or ""),
                        emitter=str((res.get("summary") or {}).get("emitter_name") or ""),
                        errors=divs,
                        source=f"e-mail ({source})",
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Auto NF-e validation failed for %s: %s", clean_name, exc)
                notes.append(f"{clean_name}: falha na validação NF-e")

    status = "processed" if doc_ids else "no_attachments"
    log = EmailIngestLog(
        company_id=company.id,
        source=source,
        message_uid=uid,
        sender=(sender or "")[:200],
        subject=(subject or "")[:300],
        attachments_count=len(doc_ids),
        document_ids=doc_ids,
        nfe_results=nfe_results,
        status=status,
        detail="; ".join(notes)[:500],
    )
    db.add(log)
    db.flush()
    return log


def sync_imap_for_company(db: Session, cfg: EmailInboxConfig, *, max_messages: int = 15) -> dict[str, Any]:
    company = db.get(Company, cfg.company_id)
    if not company:
        return {"processed": 0, "skipped": 0, "errors": ["Empresa não encontrada."], "logs": []}
    if not cfg.imap_host or not cfg.imap_username or not cfg.imap_password:
        raise HTTPException(status_code=400, detail="Configure servidor IMAP, usuário e senha antes de sincronizar.")
    _validate_imap_host(cfg.imap_host)

    processed = 0
    skipped = 0
    created_logs: list[dict[str, Any]] = []
    client: imaplib.IMAP4 | None = None
    try:
        if cfg.imap_use_ssl:
            client = imaplib.IMAP4_SSL(cfg.imap_host, cfg.imap_port, timeout=20)
        else:
            client = imaplib.IMAP4(cfg.imap_host, cfg.imap_port, timeout=20)
        client.login(cfg.imap_username, cfg.imap_password)
        folder = cfg.imap_folder or "INBOX"
        typ, _ = client.select(folder, readonly=True)
        if typ != "OK":
            raise RuntimeError(f"Não foi possível abrir a pasta IMAP '{folder}'.")
        typ, data = client.uid("search", None, "UNSEEN")
        uids = (data[0].split() if typ == "OK" and data and data[0] else [])[-max_messages:]

        for raw_uid in uids:
            uid_str = f"imap:{folder}:{raw_uid.decode('ascii', errors='ignore')}"
            typ, msg_data = client.uid("fetch", raw_uid, "(RFC822)")
            if typ != "OK" or not msg_data:
                skipped += 1
                continue
            raw_bytes = None
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                    raw_bytes = bytes(part[1])
                    break
            if not raw_bytes:
                skipped += 1
                continue
            msg = email.message_from_bytes(raw_bytes)
            sender = _decode_mime_header(msg.get("From"))
            subject = _decode_mime_header(msg.get("Subject"))
            msg_id = _decode_mime_header(msg.get("Message-ID")) or uid_str
            attachments: list[tuple[str, str, bytes]] = []
            for part in msg.walk():
                if part.is_multipart():
                    continue
                fname = _decode_mime_header(part.get_filename())
                if not fname:
                    continue
                payload = part.get_payload(decode=True)
                if payload:
                    attachments.append((fname, part.get_content_type() or "", payload))

            log = _ingest_message(
                db,
                company,
                cfg,
                source="imap",
                message_uid=msg_id,
                sender=sender,
                subject=subject,
                attachments=attachments,
            )
            if log is not None:
                processed += 1
                created_logs.append(_serialize_log(log))
            else:
                skipped += 1

        cfg.last_polled_at = utcnow()
        cfg.last_error = ""
        db.commit()
        return {"processed": processed, "skipped": skipped, "errors": [], "logs": created_logs}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        cfg.last_polled_at = utcnow()
        cfg.last_error = str(exc)[:500]
        db.commit()
        logger.warning("IMAP sync failed for company %s: %s", cfg.company_id, exc)
        return {"processed": processed, "skipped": skipped, "errors": [str(exc)[:300]], "logs": created_logs}
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:  # noqa: BLE001
                pass


def poll_due_inboxes() -> int:
    with SessionLocal() as db:
        suspended = select(Subscription.company_id).where(Subscription.status == "suspended")
        configs = db.scalars(
            select(EmailInboxConfig).where(
                EmailInboxConfig.enabled.is_(True),
                EmailInboxConfig.imap_host != "",
                EmailInboxConfig.imap_username != "",
                EmailInboxConfig.imap_password != "",
                EmailInboxConfig.company_id.not_in(suspended),
            )
        ).all()
        now = utcnow()
        polled = 0
        for cfg in configs:
            due = cfg.last_polled_at is None or (
                cfg.last_polled_at.replace(tzinfo=now.tzinfo) + timedelta(minutes=max(1, cfg.poll_interval_minutes)) <= now
            )
            if due:
                try:
                    sync_imap_for_company(db, cfg)
                    polled += 1
                except Exception:  # noqa: BLE001
                    db.rollback()
                    logger.exception("Erro ao sincronizar IMAP da empresa %s", cfg.company_id)
        return polled


@router.get("/config")
def get_config(user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = get_or_create_inbox_config(db, user.company_id)
    db.commit()
    return _serialize_config(cfg)


@router.put("/config")
def update_config(
    payload: EmailInboxConfigUpdate,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    if payload.imap_host.strip():
        _validate_imap_host(payload.imap_host.strip())
    if payload.workbook_document_id is not None:
        wb_doc = db.get(Document, payload.workbook_document_id)
        if not wb_doc or wb_doc.company_id != user.company_id:
            raise HTTPException(status_code=404, detail="Planilha de referência não encontrada.")

    cfg = get_or_create_inbox_config(db, user.company_id)
    cfg.enabled = payload.enabled
    cfg.imap_host = payload.imap_host.strip()
    cfg.imap_port = payload.imap_port
    cfg.imap_use_ssl = payload.imap_use_ssl
    cfg.imap_username = payload.imap_username.strip()
    if payload.clear_password:
        cfg.imap_password = ""
    elif payload.imap_password:
        cfg.imap_password = payload.imap_password
    cfg.imap_folder = (payload.imap_folder or "INBOX").strip() or "INBOX"
    cfg.subject_filter = payload.subject_filter.strip()
    cfg.allowed_senders = payload.allowed_senders.strip()
    cfg.poll_interval_minutes = payload.poll_interval_minutes
    cfg.auto_validate_nfe = payload.auto_validate_nfe
    cfg.workbook_document_id = payload.workbook_document_id
    cfg.last_error = ""
    audit(db, user, "email_inbox.updated", f"enabled={cfg.enabled} host={cfg.imap_host}")
    db.commit()
    return _serialize_config(cfg)


@router.post("/rotate-token")
def rotate_token(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    cfg = get_or_create_inbox_config(db, user.company_id)
    cfg.webhook_token = secrets.token_urlsafe(32)
    audit(db, user, "email_inbox.token_rotated", "")
    db.commit()
    return _serialize_config(cfg)


@router.post("/sync")
def sync_now(user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = get_or_create_inbox_config(db, user.company_id)
    res = sync_imap_for_company(db, cfg)
    audit(db, user, "email_inbox.synced", f"processed={res['processed']} errors={len(res['errors'])}")
    db.commit()
    return res


@router.get("/logs")
def list_logs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(EmailIngestLog)
        .where(EmailIngestLog.company_id == user.company_id)
        .order_by(EmailIngestLog.id.desc())
        .limit(50)
    ).all()
    return [_serialize_log(r) for r in rows]


@router.post("/webhook/{token}")
async def inbound_webhook(token: str, request: Request, db: Session = Depends(get_db)):
    cfg = db.scalar(select(EmailInboxConfig).where(EmailInboxConfig.webhook_token == token))
    if not cfg:
        raise HTTPException(status_code=404, detail="Webhook de e-mail inválido.")
    company = db.get(Company, cfg.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    sub = db.scalar(select(Subscription).where(Subscription.company_id == company.id))
    if sub and sub.status == "suspended":
        raise HTTPException(status_code=403, detail="Assinatura da empresa suspensa.")

    ctype = (request.headers.get("content-type") or "").lower()
    sender = ""
    subject = ""
    message_id = ""
    attachments: list[tuple[str, str, bytes]] = []

    if "multipart/form-data" in ctype:
        form = await request.form()
        sender = str(form.get("sender") or form.get("from") or "")
        subject = str(form.get("subject") or "")
        message_id = str(form.get("message_id") or form.get("id") or "")
        for _, val in form.multi_items():
            if hasattr(val, "filename") and hasattr(val, "read"):
                data = await val.read()
                attachments.append((val.filename or "anexo", getattr(val, "content_type", "") or "", data))
    else:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Envie JSON ou multipart/form-data com os anexos do e-mail.")
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Payload inválido.")
        sender = str(body.get("sender") or body.get("from") or "")
        subject = str(body.get("subject") or "")
        message_id = str(body.get("message_id") or body.get("id") or "")
        for item in body.get("attachments") or []:
            if not isinstance(item, dict):
                continue
            fname = str(item.get("filename") or item.get("name") or "anexo")
            mtype = str(item.get("content_type") or item.get("contentType") or "")
            b64 = item.get("content_base64") or item.get("contentBytes") or item.get("content") or ""
            if isinstance(b64, str) and b64.strip():
                try:
                    raw = base64.b64decode(b64)
                    attachments.append((fname, mtype, raw))
                except Exception:
                    continue

    log = _ingest_message(
        db,
        company,
        cfg,
        source="webhook",
        message_uid=message_id,
        sender=sender,
        subject=subject,
        attachments=attachments,
    )
    db.commit()
    if log is None:
        return {"status": "skipped", "detail": "Mensagem duplicada ou filtrada pelas regras da caixa."}
    return _serialize_log(log)
