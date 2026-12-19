import csv
import io
import secrets
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.alerts import dispatch_alert
from app.company_modules import get_company_config
from app.config import settings
from app.database import SessionLocal, get_db
from app.demo import DEMO_USER_EMAIL, is_demo_user
from app.deps import audit, current_user, require_role
from app.models import Carrier, CarrierPickup, CompanyAlertConfig, NfeValidation, PickupEvent, User, utcnow
from app.nfe import _digits, _norm_text, _spreadsheet_safe, _to_float
from app.nfe_replies import deliver, email_html, email_link, email_recipients, formatted_template, get_validation, module_config, render_template
from app.storage import company_dir, save_upload, stage_uploads

router = APIRouter(prefix="/api/v1/pickups", tags=["Coletas e Transportadoras"])
public_router = APIRouter(prefix="/api/v1/public/pickups", tags=["Rastreamento de coletas"])
Status = Literal["draft", "requested", "confirmed", "collected", "in_transit", "delivered", "overdue", "cancelled"]
STATUS_LABELS = {"draft": "Rascunho", "requested": "Solicitada", "confirmed": "Confirmada", "collected": "Coletada",
                 "in_transit": "Em trânsito", "delivered": "Entregue", "overdue": "Atrasada", "cancelled": "Cancelada"}
WAITING = ("requested", "confirmed", "overdue")
COLLECTED = ("collected", "in_transit", "delivered")
PROOF_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
PUBLIC_UPDATE = ("confirmed", "collected", "in_transit", "delivered")
Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class CarrierIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=180)
    cnpj: str = Field(default="", max_length=20)
    contact: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)


class PickupIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    carrier_id: int | None = None
    reference: str = Field(min_length=1, max_length=240)
    origin: str = Field(default="", max_length=240)
    destination: str = Field(default="", max_length=240)
    volumes: int | None = Field(default=None, ge=0, le=1_000_000_000)
    weight_kg: float | None = Field(default=None, ge=0, le=1_000_000_000)
    requested_on: date
    expected_on: date | None = None
    protocol: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=4000)
    status: Status = "requested"


class FollowupIn(BaseModel):
    detail: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class PublicTokenIn(BaseModel):
    token: Token


class CarrierUpdateIn(PublicTokenIn):
    model_config = ConfigDict(str_strip_whitespace=True)
    protocol: str = Field(max_length=120)
    status: Literal["confirmed", "collected", "in_transit", "delivered"]


def pickup_user(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    if not get_company_config(db, user.company_id)["enabled_modules"]["carrier_pickups"]:
        raise HTTPException(403, "O módulo Coletas e Transportadoras não está ativado para esta empresa.")
    return user


def carrier_for(db: Session, company_id: int, carrier_id: int) -> Carrier:
    row = db.scalar(select(Carrier).where(Carrier.id == carrier_id, Carrier.company_id == company_id))
    if not row:
        raise HTTPException(404, "Transportadora não encontrada.")
    return row


def pickup_for(db: Session, company_id: int, pickup_id: int) -> CarrierPickup:
    row = db.scalar(select(CarrierPickup).where(CarrierPickup.id == pickup_id, CarrierPickup.company_id == company_id))
    if not row:
        raise HTTPException(404, "Coleta não encontrada.")
    return row


def event(db: Session, pickup: CarrierPickup, kind: str, detail: str, **proof) -> PickupEvent:
    row = PickupEvent(company_id=pickup.company_id, pickup_id=pickup.id, kind=kind, detail=detail,
                      public_status=pickup.status if kind == "status" else None, **proof)
    db.add(row)
    return row


def carrier_view(row: Carrier) -> dict:
    return {"id": row.id, **{key: getattr(row, key) for key in CarrierIn.model_fields}}


def days_late(row: CarrierPickup, today: date) -> int:
    completion = row.collected_on or (today if row.status in WAITING else None)
    return max(0, (completion - row.expected_on).days) if completion and row.expected_on else 0


def sla_flags(row: CarrierPickup, now: datetime, hours: int) -> tuple[bool, bool]:
    changed = row.status_changed_at
    if changed.tzinfo is None:
        changed = changed.replace(tzinfo=timezone.utc)
    requested = changed
    if row.requested_on < row.created_at.date():
        requested = min(changed, datetime.combine(row.requested_on, time.min, tzinfo=timezone.utc))
    window = timedelta(hours=hours)
    return (
        row.status == "requested" and not row.protocol and now - requested >= window,
        row.status in ("confirmed", "collected", "in_transit") and now - changed >= window,
    )


def tracking_protocol(row: CarrierPickup) -> str:
    return f"COL-{row.created_at.year}-{row.id:06d}"


def new_tokens() -> dict[str, str]:
    return {"tracking_token": secrets.token_urlsafe(32), "carrier_token": secrets.token_urlsafe(32)}


def sharing_tokens(row: CarrierPickup) -> dict:
    return {"tracking_token": row.tracking_token, "carrier_token": row.carrier_token}


def company_sla(db: Session, company_id: int) -> int:
    return db.scalar(select(CompanyAlertConfig.pickup_sla_hours).where(CompanyAlertConfig.company_id == company_id)) or 24


def pickup_view(row: CarrierPickup, sla_hours: int, now: datetime | None = None) -> dict:
    now = now or utcnow()
    today = now.date()
    days = days_late(row, today)
    unconfirmed, stalled = sla_flags(row, now, sla_hours)
    return {"id": row.id, "validation_id": row.validation_id, "created_at": row.created_at, "tracking_protocol": tracking_protocol(row),
            "collected_on": row.collected_on, "overdue": row.status in WAITING and days > 0, "days_late": days,
            "unconfirmed": unconfirmed, "stalled": stalled, "sla_hours": sla_hours, "status_changed_at": row.status_changed_at,
            **{key: getattr(row, key) for key in PickupIn.model_fields}}


def event_view(row: PickupEvent) -> dict:
    return {"id": row.id, "kind": row.kind, "detail": row.detail, "created_at": row.created_at, "proof_name": row.proof_name}


def carrier_values(payload: CarrierIn) -> dict:
    values = payload.model_dump()
    values["email"] = ",".join(email_recipients(payload.email))
    if len(values["email"]) > 254:
        raise HTTPException(422, "Use até 254 caracteres para os e-mails de contato da transportadora.")
    return values


@router.get("/carriers")
def carriers(user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Carrier).where(Carrier.company_id == user.company_id).order_by(Carrier.name, Carrier.id))
    return [carrier_view(row) for row in rows]


@router.post("/carriers", status_code=201)
def create_carrier(payload: CarrierIn, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = Carrier(company_id=user.company_id, **carrier_values(payload))
    db.add(row)
    db.commit()
    return carrier_view(row)


@router.put("/carriers/{carrier_id}")
def update_carrier(carrier_id: int, payload: CarrierIn, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = carrier_for(db, user.company_id, carrier_id)
    for key, value in carrier_values(payload).items():
        setattr(row, key, value)
    db.commit()
    return carrier_view(row)


@router.delete("/carriers/{carrier_id}", status_code=204)
def delete_carrier(carrier_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = carrier_for(db, user.company_id, carrier_id)
    db.execute(update(CarrierPickup).where(CarrierPickup.company_id == user.company_id,
                                           CarrierPickup.carrier_id == row.id).values(carrier_id=None, carrier_token=None))
    audit(db, user, "pickup.carrier_deleted", row.name)
    db.delete(row)
    db.commit()


def delete_pickups(db: Session, company_id: int, pickup_id: int | None = None) -> None:
    scope = CarrierPickup.company_id == company_id
    if pickup_id is not None:
        scope = scope & (CarrierPickup.id == pickup_id)
    ids = select(CarrierPickup.id).where(scope)
    events = PickupEvent.company_id == company_id, PickupEvent.pickup_id.in_(ids)
    names = db.scalars(delete(PickupEvent).where(*events).returning(PickupEvent.stored_name)).all()
    db.execute(delete(CarrierPickup).where(scope))
    folder = company_dir(company_id, "pickup_proofs")
    with stage_uploads(folder / name for name in names if name):
        db.commit()


@router.delete("/history", status_code=204)
def clear_history(admin: User = Depends(require_role("admin")), user: User = Depends(pickup_user),
                  db: Session = Depends(get_db)):
    audit(db, admin, "pickup.history_cleared")
    delete_pickups(db, user.company_id)


@router.delete("/{pickup_id}", status_code=204)
def delete_pickup(pickup_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = pickup_for(db, user.company_id, pickup_id)
    audit(db, user, "pickup.deleted", row.reference)
    delete_pickups(db, user.company_id, row.id)


def pickup_rows(db: Session, company_id: int):
    return db.scalars(select(CarrierPickup).where(CarrierPickup.company_id == company_id).order_by(CarrierPickup.id.desc()))


@router.get("")
def pickups(user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    now = utcnow()
    sla_hours = company_sla(db, user.company_id)
    return [pickup_view(row, sla_hours, now) for row in pickup_rows(db, user.company_id)]


def validate_pickup(db: Session, user: User, payload: PickupIn, *, allow_unassigned: bool = False) -> None:
    if payload.carrier_id is not None:
        carrier_for(db, user.company_id, payload.carrier_id)
    if payload.status not in ("draft", "cancelled"):
        if not allow_unassigned and (payload.carrier_id is None or payload.expected_on is None):
            raise HTTPException(422, "Informe a transportadora e a data prevista para registrar a solicitação.")
        if payload.expected_on is None:
            raise HTTPException(422, "Informe a data prevista para registrar a solicitação.")
    if payload.expected_on and payload.expected_on < payload.requested_on:
        raise HTTPException(422, "A data prevista não pode ser anterior à solicitação.")


@router.post("", status_code=201)
def create_pickup(payload: PickupIn, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    validate_pickup(db, user, payload)
    row = CarrierPickup(company_id=user.company_id, **payload.model_dump(), **new_tokens(),
                        collected_on=date.today() if payload.status in COLLECTED else None)
    db.add(row)
    db.flush()
    event(db, row, "status", STATUS_LABELS[row.status])
    db.commit()
    return pickup_view(row, company_sla(db, user.company_id))


def pickup_validation(db: Session, user: User, validation_id: int) -> NfeValidation:
    validation = get_validation(db, user.company_id, validation_id)
    if validation.result["decision"] != "LIBERAR":
        raise HTTPException(409, "Somente uma NF-e sem divergências pode gerar uma coleta.")
    return validation


def matching_carrier(data: dict, candidates: list[Carrier]) -> Carrier | None:
    tax_id = _digits(data.get("carrier_cnpj"))
    name = _norm_text(data.get("carrier_name") or "")
    if tax_id:
        matches = [carrier for carrier in candidates if _digits(carrier.cnpj) == tax_id]
        if matches:
            return matches[0] if len(matches) == 1 else None
    matches = [carrier for carrier in candidates if name and _norm_text(carrier.name) == name
               and (not tax_id or not _digits(carrier.cnpj))]
    return matches[0] if len(matches) == 1 else None


def pickup_from_validation(db: Session, user: User, validation_id: int) -> CarrierPickup:
    module_config(db, user)
    validation = pickup_validation(db, user, validation_id)
    existing = select(CarrierPickup).where(CarrierPickup.company_id == user.company_id, CarrierPickup.validation_id == validation.id)
    row = db.scalar(existing)
    if row:
        return row
    data = validation.pickup_data
    candidates = list(db.scalars(select(Carrier).where(Carrier.company_id == user.company_id).order_by(Carrier.id)))
    carrier = matching_carrier(data, candidates)
    volumes = _to_float(data.get("volumes_qty"))
    weight = _to_float(data.get("gross_weight"))
    row = CarrierPickup(company_id=user.company_id, validation_id=validation.id, status="draft", **new_tokens(),
                        carrier_id=carrier.id if carrier else None, reference=str(data.get("nf_number") or validation.filename)[:240],
                        origin=str(data.get("emitter_name") or "")[:240], destination=str(data.get("recipient_name") or "")[:240],
                        volumes=int(volumes) if volumes is not None and 0 <= volumes <= 1e9 else None,
                        weight_kg=weight if weight is not None and 0 <= weight <= 1e9 else None,
                        requested_on=date.today(), protocol="", notes="")
    db.add(row)
    try:
        db.flush()
        event(db, row, "status", "Rascunho criado a partir da validação de NF-e.")
        db.commit()
    except IntegrityError:
        db.rollback()
        row = db.scalar(existing)
        if row is None:
            raise
    return row


@router.post("/from-nfe/{validation_id}", status_code=201)
def from_nfe(validation_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    return pickup_view(pickup_from_validation(db, user, validation_id), company_sla(db, user.company_id))


@router.get("/from-nfe/{validation_id}/email-carriers")
def pickup_email_carriers(validation_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    module_config(db, user)
    validation = pickup_validation(db, user, validation_id)
    candidates = list(db.scalars(select(Carrier).where(Carrier.company_id == user.company_id).order_by(Carrier.name, Carrier.id)))
    match = matching_carrier(validation.pickup_data, candidates)
    return {"carriers": [{"id": row.id, "name": row.name, "email": row.email} for row in candidates],
            "default_carrier_id": match.id if match else None}


def pickup_email_message(db: Session, user: User, validation_id: int, carrier_id: int) -> tuple[list[str], dict, str]:
    cfg = module_config(db, user)
    validation = pickup_validation(db, user, validation_id)
    carrier = carrier_for(db, user.company_id, carrier_id)
    data = validation.pickup_data

    def amount(field: str, unit: str = "") -> str:
        value = _to_float(data.get(field))
        return "Não informado" if value is None else f"{value:g}".replace(".", ",") + unit

    variables = {
        "nf_number": str(data.get("nf_number") or validation.filename),
        "partner": str(data.get("emitter_name") or cfg["partner_label"]),
        "company": user.company.name,
        "carrier": carrier.name,
        "carrier_contact": carrier.contact or carrier.name,
        "pickup_phone": str(data.get("pickup_phone") or "Não informado"),
        "pickup_address": str(data.get("pickup_address") or "Não informado"),
        "recipient": str(data.get("recipient_name") or "Não informado"),
        "delivery_address": str(data.get("delivery_address") or "Não informado"),
        "volumes": amount("volumes_qty"),
        "gross_weight": amount("gross_weight", " kg"),
    }
    subject = " ".join(render_template(cfg["pickup_subject"], variables).split())[:240]
    body = render_template(cfg["pickup_body"], variables).strip()
    if cfg["email_signature"]:
        body += "\n\n" + cfg["email_signature"]
    return email_recipients(carrier.email), {
        "subject": subject, "text_body": body, "html_body": email_html(formatted_template(body)),
    }, cfg["reply_to"] or user.email


@router.get("/from-nfe/{validation_id}/email/{carrier_id}/preview")
def pickup_email_preview(validation_id: int, carrier_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    recipients, message, _ = pickup_email_message(db, user, validation_id, carrier_id)
    return {**message, "mailto": email_link(recipients, message["subject"], message["text_body"])}


@router.post("/from-nfe/{validation_id}/email/{carrier_id}")
def send_pickup_email(validation_id: int, carrier_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    recipients, message, reply_to = pickup_email_message(db, user, validation_id, carrier_id)
    if not recipients:
        raise HTTPException(422, "Informe os e-mails no cadastro da transportadora.")
    delivery, mailto = deliver(recipients, message["subject"], message["text_body"], message["html_body"],
                               demo=is_demo_user(user), reply_to=reply_to)
    audit(db, user, "pickup.request_email", f"NF-e: {validation_id}; transportadora: {carrier_id}; {delivery}")
    db.commit()
    return {"delivery": delivery, "mailto": mailto}


@router.get("/report/{fmt}")
def export_delays(fmt: Literal["xlsx", "csv"], user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    today = date.today()
    names = {row.id: row.name for row in db.scalars(select(Carrier).where(Carrier.company_id == user.company_id))}
    rows = [("Transportadora", "NF-e / Pedido", "Status", "Solicitada em", "Prevista para", "Coletada em", "Dias de atraso", "Protocolo")]
    for row in pickup_rows(db, user.company_id):
        delay = days_late(row, today)
        if delay:
            rows.append((names.get(row.carrier_id, ""), row.reference, "Atrasada" if row.status in WAITING else STATUS_LABELS[row.status],
                         row.requested_on.isoformat(), row.expected_on.isoformat(),
                         row.collected_on.isoformat() if row.collected_on else "", delay, row.protocol))
    headers = {"Content-Disposition": f'attachment; filename="atrasos-transportadoras.{fmt}"'}
    rows = [tuple(_spreadsheet_safe(cell) for cell in row) for row in rows]
    if fmt == "csv":
        output = io.StringIO()
        csv.writer(output, delimiter=";").writerows(rows)
        return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv", headers=headers)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Atrasos por transportadora"
    for row in rows:
        sheet.append(row)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    buffer = io.BytesIO()
    workbook.save(buffer)
    return Response(buffer.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=headers)


@router.put("/{pickup_id}")
def update_pickup(pickup_id: int, payload: PickupIn, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = pickup_for(db, user.company_id, pickup_id)
    validate_pickup(db, user, payload, allow_unassigned=row.carrier_id is None and row.status != "draft")
    if row.status != payload.status:
        change_status(db, row, payload.status)
    else:
        event(db, row, "update", "Dados da coleta atualizados.")
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    db.commit()
    return pickup_view(row, company_sla(db, user.company_id))


def change_status(db: Session, row: CarrierPickup, status: str, *, source: str = "") -> None:
    previous = row.status
    row.status = status
    row.status_changed_at = utcnow()
    if status in COLLECTED:
        row.collected_on = row.collected_on or date.today()
    elif status in WAITING or status == "draft":
        row.collected_on = None
    event(db, row, "status", f"{STATUS_LABELS[previous]} → {STATUS_LABELS[status]}{source}")


@router.get("/{pickup_id}/links")
def get_links(pickup_id: int, response: Response, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return sharing_tokens(pickup_for(db, user.company_id, pickup_id))


@router.post("/{pickup_id}/links/{kind}/{action}")
def change_link(pickup_id: int, kind: Literal["tracking", "carrier"], action: Literal["regenerate", "revoke"],
                response: Response, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    row = pickup_for(db, user.company_id, pickup_id)
    setattr(row, f"{kind}_token", secrets.token_urlsafe(32) if action == "regenerate" else None)
    event(db, row, "sharing", f"Link {'de rastreamento' if kind == 'tracking' else 'da transportadora'} "
          f"{'gerado' if action == 'regenerate' else 'revogado'}.")
    db.commit()
    return sharing_tokens(row)


@router.get("/{pickup_id}/history")
def history(pickup_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    pickup_for(db, user.company_id, pickup_id)
    rows = db.scalars(select(PickupEvent).where(PickupEvent.pickup_id == pickup_id, PickupEvent.company_id == user.company_id)
                      .order_by(PickupEvent.id.desc()))
    return [event_view(row) for row in rows]


@router.post("/{pickup_id}/followups", status_code=201)
def followup(pickup_id: int, payload: FollowupIn, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = event(db, pickup_for(db, user.company_id, pickup_id), "followup", payload.detail.strip())
    db.commit()
    return event_view(row)


@router.post("/{pickup_id}/proofs", status_code=201)
async def upload_proof(pickup_id: int, file: Annotated[UploadFile, File()], user: User = Depends(pickup_user),
                       db: Session = Depends(get_db)):
    return event_view(await store_proof(db, pickup_for(db, user.company_id, pickup_id), file))


async def store_proof(db: Session, pickup: CarrierPickup, file: UploadFile, *, source: str = "") -> PickupEvent:
    stored, path, _, _ = await save_upload(file, pickup.company_id, "pickup_proofs", PROOF_EXTENSIONS)
    name = Path((file.filename or "").replace("\\", "/")).name[:255]
    row = event(db, pickup, "proof", f"Comprovante anexado{source}.", proof_name=name, stored_name=stored)
    try:
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return row


@router.get("/{pickup_id}/proofs/{event_id}")
def download_proof(pickup_id: int, event_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    row = db.scalar(select(PickupEvent).where(PickupEvent.id == event_id, PickupEvent.pickup_id == pickup_id,
                                              PickupEvent.company_id == user.company_id, PickupEvent.kind == "proof"))
    if not row:
        raise HTTPException(404, "Comprovante não encontrado.")
    path = company_dir(user.company_id, "pickup_proofs") / row.stored_name
    if not path.is_file():
        raise HTTPException(410, "Arquivo do comprovante indisponível.")
    return FileResponse(path, filename=row.proof_name, media_type="application/octet-stream")


@router.post("/{pickup_id}/reminder")
def send_reminder(pickup_id: int, user: User = Depends(pickup_user), db: Session = Depends(get_db)):
    pickup = pickup_for(db, user.company_id, pickup_id)
    if pickup.status not in (*WAITING, "collected", "in_transit"):
        raise HTTPException(409, "A cobrança está disponível para coletas em andamento.")
    carrier = carrier_for(db, user.company_id, pickup.carrier_id)
    if not carrier.email:
        raise HTTPException(422, "Informe um e-mail no cadastro da transportadora.")
    subject = f"Acompanhamento da coleta — {' '.join(pickup.reference.split())}"[:240]
    body = (f"Olá, {carrier.contact or carrier.name},\n\nPor favor, confirme o protocolo, a previsão ou o andamento de {pickup.reference}.\n"
            f"Protocolo de acompanhamento: {tracking_protocol(pickup)}\n"
            f"Protocolo da transportadora: {pickup.protocol or 'não informado'}\nData prevista: {pickup.expected_on:%d/%m/%Y}\n")
    base = settings.public_app_url.rstrip("/")
    if pickup.carrier_token:
        body += f"\nLink privado para a transportadora atualizar a coleta (não compartilhe): {base}/#atualizar-coleta={pickup.carrier_token}\n"
    if pickup.tracking_token:
        body += f"\nLink de acompanhamento (somente leitura): {base}/#coleta={pickup.tracking_token}\n"
    body += f"\n{user.company.name}"
    delivery, mailto = deliver(email_recipients(carrier.email), subject, body, demo=is_demo_user(user))
    row = event(db, pickup, "reminder", f"Cobrança por e-mail para {carrier.email}: "
                + {"sent": "enviada.", "manual": "preparada para envio manual.",
                   "partial": "envio parcial.", "failed": "falha no envio."}[delivery])
    audit(db, user, "pickup.reminder", f"{pickup.id}: {delivery}")
    db.commit()
    return {"event": event_view(row), "delivery": delivery, "mailto": mailto}


def public_pickup(db: Session, token: str, *, carrier: bool, lock: bool = False) -> CarrierPickup:
    column = CarrierPickup.carrier_token if carrier else CarrierPickup.tracking_token
    query = select(CarrierPickup).where(column == token)
    row = db.scalar(query.with_for_update() if lock else query)
    if not row or not get_company_config(db, row.company_id)["enabled_modules"]["carrier_pickups"]:
        raise HTTPException(404, "Link de coleta inválido ou revogado.")
    return row


def public_view(db: Session, row: CarrierPickup, *, carrier: bool = False) -> dict:
    history = db.scalars(select(PickupEvent).where(PickupEvent.pickup_id == row.id, PickupEvent.company_id == row.company_id,
                                                  or_(PickupEvent.public_status.is_not(None), PickupEvent.kind == "proof"))
                         .order_by(PickupEvent.id.desc()).limit(50))
    available_updates = []
    if row.status not in ("draft", "cancelled"):
        start = PUBLIC_UPDATE.index(row.status) if row.status in PUBLIC_UPDATE else 0
        available_updates = PUBLIC_UPDATE[start:]
    result = {"tracking_protocol": tracking_protocol(row), "status": STATUS_LABELS[row.status],
              "requested_on": row.requested_on, "expected_on": row.expected_on, "collected_on": row.collected_on,
              "history": [{"status": STATUS_LABELS[e.public_status] if e.public_status else "Comprovante recebido",
                           "created_at": e.created_at} for e in history]}
    if carrier:
        result.update({"carrier_protocol": row.protocol, "can_attach_proof": bool(available_updates),
                       "update_options": [{"value": status, "label": STATUS_LABELS[status]} for status in available_updates]})
    return result


@public_router.post("/track")
def track_public(payload: PublicTokenIn, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return public_view(db, public_pickup(db, payload.token, carrier=False))


@public_router.post("/carrier")
def carrier_public(payload: PublicTokenIn, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return public_view(db, public_pickup(db, payload.token, carrier=True), carrier=True)


@public_router.post("/carrier/update")
def update_public(payload: CarrierUpdateIn, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    row = public_pickup(db, payload.token, carrier=True, lock=True)
    if row.status in ("draft", "cancelled") or (
        row.status in PUBLIC_UPDATE and PUBLIC_UPDATE.index(payload.status) < PUBLIC_UPDATE.index(row.status)
    ):
        raise HTTPException(409, "Esta alteração não está disponível para a coleta.")
    if row.protocol != payload.protocol:
        row.protocol = payload.protocol
        event(db, row, "followup", "Protocolo atualizado pela transportadora.")
    if row.status != payload.status:
        change_status(db, row, payload.status, source=" (transportadora)")
    db.commit()
    return public_view(db, row, carrier=True)


@public_router.post("/carrier/proof", status_code=201)
async def public_proof(token: Annotated[str, Form(pattern=r"^[A-Za-z0-9_-]{43}$")], file: Annotated[UploadFile, File()],
                       response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    row = public_pickup(db, token, carrier=True, lock=True)
    if row.status in ("draft", "cancelled"):
        raise HTTPException(409, "O envio de comprovantes não está disponível para esta coleta.")
    await store_proof(db, row, file, source=" pela transportadora")
    return public_view(db, row, carrier=True)


def check_overdue_pickup_alerts(today: date | None = None, *, now: datetime | None = None) -> int:
    now = now or utcnow()
    today = today or now.date()
    count = 0
    with SessionLocal() as db:
        demo_company = select(User.company_id).where(User.email == DEMO_USER_EMAIL)
        rows = db.execute(select(CarrierPickup, CompanyAlertConfig.pickup_sla_hours)
                          .join(CompanyAlertConfig, CompanyAlertConfig.company_id == CarrierPickup.company_id)
                          .where(CarrierPickup.status.in_((*WAITING, "collected", "in_transit")),
                                 CompanyAlertConfig.enabled.is_(True), CompanyAlertConfig.notify_pickup_overdue.is_(True),
                                 CarrierPickup.company_id.not_in(demo_company))).all()
        enabled = {company_id: get_company_config(db, company_id)["enabled_modules"]["carrier_pickups"]
                   for company_id in {row.company_id for row, _ in rows}}
        for row, hours in rows:
            if not enabled[row.company_id]:
                continue
            unconfirmed, stalled = sla_flags(row, now, hours)
            alerts = []
            if row.status in WAITING and days_late(row, today) > 0:
                alerts.append(("pickup_overdue", "Coleta atrasada", f"Prevista para {row.expected_on:%d/%m/%Y}.", row.expected_on))
            if unconfirmed:
                alerts.append(("pickup_unconfirmed", "Coleta sem confirmação", f"Sem protocolo ou confirmação há pelo menos {hours} h.", row.status_changed_at))
            if stalled:
                alerts.append(("pickup_stalled", "Coleta parada", f"Status {STATUS_LABELS[row.status]} sem mudança há pelo menos {hours} h.", row.status_changed_at))
            for alert, label, detail, milestone in alerts:
                logs = dispatch_alert(db, row.company_id, event_type=alert,
                                      subject=f"{label} — {' '.join(row.reference.split())}"[:240],
                                      message=f"Coleta {row.reference}. {detail} Protocolo: {row.protocol or 'não informado'}.",
                                      dedup_key=f"{alert}:{row.id}:{milestone.isoformat()}")
                count += len(logs)
        db.commit()
    return count


def seed_demo_pickups(db: Session, company_id: int) -> None:
    if db.scalar(select(Carrier.id).where(Carrier.company_id == company_id).limit(1)):
        return
    carrier = Carrier(company_id=company_id, name="Transporte Aurora (Demo)", cnpj="", contact="Equipe de expedição",
                      email="", phone="")
    db.add(carrier)
    db.flush()
    today = date.today()
    for reference, requested_on, expected_on, status, protocol in (
        ("NF 000438 — Pedido DEMO-12", today - timedelta(days=5), today - timedelta(days=1), "requested", ""),
        ("NF 000441 — Pedido DEMO-18", today - timedelta(days=2), today + timedelta(days=3), "confirmed", "DEMO-0001"),
    ):
        row = CarrierPickup(company_id=company_id, carrier_id=carrier.id, reference=reference, **new_tokens(),
                            origin="Depósito Aurora", destination="Centro de distribuição Horizonte", volumes=4,
                            weight_kg=28.5, requested_on=requested_on, expected_on=expected_on, protocol=protocol,
                            notes="Dados fictícios para demonstração.", status=status,
                            status_changed_at=utcnow() - timedelta(hours=36))
        db.add(row)
        db.flush()
        event(db, row, "status", STATUS_LABELS[status])
