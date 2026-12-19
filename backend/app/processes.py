from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps import ROLE_LEVEL, audit, current_user, require_role
from app.models import Process, User
from app.schemas import ProcessIn, ProcessView

router = APIRouter(prefix="/api/v1/processes", tags=["Processos"])


def get_process(db: Session, user: User, process_id: int) -> Process:
    row = db.get(Process, process_id)
    if not row or row.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Processo não encontrado.")
    return row


def check_owner(db: Session, user: User, owner_id: int | None) -> None:
    if owner_id is not None:
        owner = db.get(User, owner_id)
        if not owner or owner.company_id != user.company_id:
            raise HTTPException(status_code=422, detail="Responsável inválido.")


@router.get("", response_model=list[ProcessView])
def list_processes(status: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Process).where(Process.company_id == user.company_id)
    if status:
        q = q.where(Process.status == status)
    return db.scalars(q.order_by(Process.due_date.is_(None), Process.due_date, Process.id.desc())).all()


@router.post("", response_model=ProcessView, status_code=201)
def create_process(payload: ProcessIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_owner(db, user, payload.owner_id)
    row = Process(company_id=user.company_id, created_by=user.id, **payload.model_dump())
    db.add(row)
    audit(db, user, "process.created", payload.title)
    db.commit()
    db.refresh(row)
    return row


@router.put("/{process_id}", response_model=ProcessView)
def update_process(process_id: int, payload: ProcessIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_process(db, user, process_id)
    check_owner(db, user, payload.owner_id)
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/history", status_code=204)
def clear_history(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    db.execute(delete(Process).where(Process.company_id == user.company_id))
    audit(db, user, "process.history_cleared")
    db.commit()


@router.delete("/{process_id}", status_code=204)
def delete_process(process_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_process(db, user, process_id)
    if row.created_by != user.id and ROLE_LEVEL.get(user.role, 0) < ROLE_LEVEL["manager"]:
        raise HTTPException(status_code=403, detail="Somente gestores ou o criador podem excluir este processo.")
    audit(db, user, "process.deleted", row.title)
    db.delete(row)
    db.commit()
