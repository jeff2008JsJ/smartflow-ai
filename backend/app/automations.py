import asyncio
import logging
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.database import SessionLocal, get_db
from app.deps import audit, current_user, require_role
from app.models import Automation, AutomationRun, Integration, Process, Subscription, User, utcnow
from app.plans import enforce_limit
from app.schemas import AutomationIn, AutomationView, RunView
from app.webhooks import WebhookError, send_webhook

router = APIRouter(prefix="/api/v1/automations", tags=["Automações"])
log = logging.getLogger("smartflow.scheduler")


def render(text: str, automation: Automation) -> str:
    now = utcnow()
    return (text or "").replace("{data}", now.strftime("%d/%m/%Y")).replace("{hora}", now.strftime("%H:%M")).replace("{automacao}", automation.name)


def validate_config(db: Session, company_id: int, payload: AutomationIn) -> dict:
    cfg = payload.action_config or {}
    if payload.trigger_type == "schedule" and not payload.interval_minutes:
        raise HTTPException(status_code=422, detail="Informe o intervalo (mínimo 5 minutos) para automações agendadas.")
    if payload.action_type == "create_process":
        title = str(cfg.get("title", "")).strip()
        if len(title) < 2:
            raise HTTPException(status_code=422, detail="Informe o título do processo a ser criado.")
        return {"title": title[:200], "description": str(cfg.get("description", ""))[:2000],
                "priority": cfg.get("priority") if cfg.get("priority") in ("low", "medium", "high") else "medium"}
    if payload.action_type == "webhook":
        integ = db.get(Integration, int(cfg.get("integration_id") or 0))
        if not integ or integ.company_id != company_id:
            raise HTTPException(status_code=422, detail="Selecione uma integração válida.")
        return {"integration_id": integ.id, "message": str(cfg.get("message", ""))[:2000]}
    return {"message": str(cfg.get("message", "")).strip()[:2000] or "Execução registrada."}


def schedule_next(row: Automation) -> None:
    row.next_run_at = utcnow() + timedelta(minutes=row.interval_minutes) if row.is_active and row.trigger_type == "schedule" and row.interval_minutes else None


def execute(db: Session, row: Automation, trigger: str) -> AutomationRun:
    run = AutomationRun(company_id=row.company_id, automation_id=row.id, trigger=trigger, status="running")
    db.add(run)
    cfg = row.action_config or {}
    try:
        if row.action_type == "create_process":
            proc = Process(company_id=row.company_id, title=render(cfg["title"], row)[:200],
                           description=render(cfg.get("description", ""), row), priority=cfg.get("priority", "medium"))
            db.add(proc)
            db.flush()
            run.status, run.output = "success", f"Processo #{proc.id} criado: {proc.title}"
        elif row.action_type == "webhook":
            integ = db.get(Integration, cfg.get("integration_id"))
            if not integ or integ.company_id != row.company_id or not integ.is_active:
                raise WebhookError("Integração inexistente ou inativa.")
            code, body = send_webhook(integ.url, integ.secret, {"event": "automation.run", "automation": row.name,
                                                                "message": render(cfg.get("message", ""), row), "sent_at": utcnow()})
            integ.last_status = f"HTTP {code}"
            run.status = "success" if 200 <= code < 300 else "failed"
            run.output = f"HTTP {code} {body[:300]}"
        else:
            run.status, run.output = "success", render(cfg.get("message", ""), row)
    except (WebhookError, KeyError) as exc:
        run.status, run.output = "failed", str(exc)
    run.finished_at = row.last_run_at = utcnow()
    schedule_next(row)
    db.commit()
    db.refresh(run)
    return run


def get_automation(db: Session, user: User, automation_id: int) -> Automation:
    row = db.get(Automation, automation_id)
    if not row or row.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Automação não encontrada.")
    return row


@router.get("", response_model=list[AutomationView])
def list_automations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Automation).where(Automation.company_id == user.company_id).order_by(Automation.id.desc())).all()


@router.post("", response_model=AutomationView, status_code=201)
def create_automation(payload: AutomationIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    enforce_limit(db, user.company, "automations")
    data = payload.model_dump()
    data["action_config"] = validate_config(db, user.company_id, payload)
    row = Automation(company_id=user.company_id, created_by=user.id, **data)
    schedule_next(row)
    db.add(row)
    audit(db, user, "automation.created", payload.name)
    db.commit()
    db.refresh(row)
    return row


@router.put("/{automation_id}", response_model=AutomationView)
def update_automation(automation_id: int, payload: AutomationIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    row = get_automation(db, user, automation_id)
    data = payload.model_dump()
    data["action_config"] = validate_config(db, user.company_id, payload)
    for key, value in data.items():
        setattr(row, key, value)
    schedule_next(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/{automation_id}", status_code=204)
def delete_automation(automation_id: int, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    row = get_automation(db, user, automation_id)
    audit(db, user, "automation.deleted", row.name)
    db.delete(row)
    db.commit()


@router.post("/{automation_id}/run", response_model=RunView)
def run_now(automation_id: int, user: User = Depends(require_role("member")), db: Session = Depends(get_db)):
    row = get_automation(db, user, automation_id)
    return execute(db, row, "manual")


@router.get("/runs", response_model=list[RunView])
def list_runs(automation_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(AutomationRun).where(AutomationRun.company_id == user.company_id)
    if automation_id:
        q = q.where(AutomationRun.automation_id == automation_id)
    return db.scalars(q.order_by(AutomationRun.id.desc()).limit(100)).all()


def run_due_automations() -> int:
    with SessionLocal() as db:
        suspended = select(Subscription.company_id).where(Subscription.status == "suspended")
        stmt = select(Automation).where(
            Automation.is_active.is_(True), Automation.trigger_type == "schedule",
            Automation.next_run_at <= utcnow(), Automation.company_id.not_in(suspended),
        ).limit(50)
        if db.bind and db.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update(skip_locked=True)
        due = db.scalars(stmt).all()
        # Reserva o próximo horário antes de executar ações externas para evitar disparo duplicado em múltiplos workers.
        for row in due:
            schedule_next(row)
        if due:
            db.commit()
        for row in due:
            try:
                execute(db, row, "schedule")
            except Exception:  # noqa: BLE001 - uma falha não deve parar o agendador
                db.rollback()
                log.exception("Falha ao executar automação %s", row.id)
        return len(due)


async def scheduler_loop() -> None:
    from app.alerts import check_due_process_alerts
    from app.email_inbox import poll_due_inboxes
    from app.pickups import check_overdue_pickup_alerts
    while True:
        try:
            await run_in_threadpool(run_due_automations)
            await run_in_threadpool(poll_due_inboxes)
            await run_in_threadpool(check_due_process_alerts)
            await run_in_threadpool(check_overdue_pickup_alerts)
        except Exception:  # noqa: BLE001
            log.exception("Erro no agendador")
        await asyncio.sleep(settings.scheduler_interval_seconds)
