import csv
import io
from datetime import timedelta
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps import current_user
from app.models import Automation, AutomationRun, Process, User, utcnow
from app.plans import usage

router = APIRouter(prefix="/api/v1/reports", tags=["Relatórios"])


@router.get("/summary")
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    cid, now = user.company_id, utcnow()
    since = now - timedelta(days=30)
    by_status = dict(db.execute(select(Process.status, func.count()).where(Process.company_id == cid).group_by(Process.status)).all())
    overdue = db.scalar(select(func.count()).select_from(Process).where(
        Process.company_id == cid, Process.status != "done", Process.due_date < now.date())) or 0
    runs = db.execute(select(AutomationRun.status, AutomationRun.started_at, Automation.minutes_saved)
                      .join(Automation, Automation.id == AutomationRun.automation_id)
                      .where(AutomationRun.company_id == cid, AutomationRun.started_at >= since)).all()
    minutes = sum(m for s, _, m in runs if s == "success")
    daily: dict[str, dict] = {}
    for i in range(13, -1, -1):
        daily[(now - timedelta(days=i)).strftime("%Y-%m-%d")] = {"success": 0, "failed": 0}
    for s, started, _ in runs:
        key = started.strftime("%Y-%m-%d")
        if key in daily and s in daily[key]:
            daily[key][s] += 1
    return {
        "processes": {"total": sum(by_status.values()), "by_status": by_status, "overdue": overdue,
                      "open": sum(v for k, v in by_status.items() if k != "done")},
        "automations": {"active": db.scalar(select(func.count()).select_from(Automation).where(Automation.company_id == cid, Automation.is_active.is_(True))) or 0,
                        "runs_30d": len(runs), "success_30d": sum(1 for r in runs if r[0] == "success"),
                        "failed_30d": sum(1 for r in runs if r[0] == "failed")},
        "hours_saved_30d": round(minutes / 60, 1),
        "daily_runs": [{"day": k, **v} for k, v in daily.items()],
        "usage": usage(db, cid),
    }


def _csv_safe(value: object) -> object:
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@router.get("/processes.csv")
def processes_csv(user: User = Depends(current_user), db: Session = Depends(get_db)):
    names = {u.id: u.name for u in db.scalars(select(User).where(User.company_id == user.company_id))}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ID", "Título", "Status", "Prioridade", "Responsável", "Prazo", "Criado em"])
    for p in db.scalars(select(Process).where(Process.company_id == user.company_id).order_by(Process.id)):
        w.writerow([p.id, _csv_safe(p.title), p.status, p.priority, _csv_safe(names.get(p.owner_id, "")), p.due_date or "", p.created_at.strftime("%Y-%m-%d %H:%M")])
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=processos.csv"})
