import hashlib
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.deps import audit, require_role
from app.mailer import send_invite_email
from app.models import AuditLog, Invitation, User, utcnow
from app.plans import enforce_limit
from app.schemas import InviteCreate, InviteView, MemberView, RoleUpdate

router = APIRouter(prefix="/api/v1/users", tags=["Usuários e permissões"])


@router.get("", response_model=list[MemberView])
def list_users(user: User = Depends(require_role("member")), db: Session = Depends(get_db)):
    return db.scalars(select(User).where(User.company_id == user.company_id).order_by(User.name)).all()


def company_user(db: Session, admin: User, user_id: int) -> User:
    target = db.get(User, user_id)
    if not target or target.company_id != admin.company_id:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    return target


def admins_left(db: Session, company_id: int, excluding: int) -> int:
    return len(db.scalars(select(User.id).where(User.company_id == company_id, User.role == "admin", User.id != excluding)).all())


@router.patch("/{user_id}/role", response_model=MemberView)
def change_role(user_id: int, payload: RoleUpdate, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    target = company_user(db, admin, user_id)
    if target.role == "admin" and payload.role != "admin" and not admins_left(db, admin.company_id, target.id):
        raise HTTPException(status_code=400, detail="A empresa precisa de pelo menos um administrador.")
    target.role = payload.role
    audit(db, admin, "user.role_changed", f"{target.email} -> {payload.role}")
    db.commit()
    return target


@router.delete("/{user_id}", status_code=204)
def remove_user(user_id: int, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    target = company_user(db, admin, user_id)
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Você não pode remover a própria conta.")
    audit(db, admin, "user.removed", target.email)
    db.delete(target)
    db.commit()


@router.get("/invitations", response_model=list[InviteView])
def list_invites(admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    return db.scalars(select(Invitation).where(Invitation.company_id == admin.company_id).order_by(Invitation.id.desc())).all()


@router.post("/invitations", status_code=201)
def create_invite(payload: InviteCreate, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Já existe uma conta com este e-mail.")
    enforce_limit(db, admin.company, "users")
    token = secrets.token_urlsafe(32)
    inv = Invitation(company_id=admin.company_id, email=email, role=payload.role, created_by=admin.id,
                     token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=utcnow() + timedelta(days=7))
    db.add(inv)
    audit(db, admin, "user.invited", f"{email} ({payload.role})")
    db.commit()
    invite_url = f"{settings.public_app_url.rstrip('/')}/?convite={token}"
    email_sent = send_invite_email(email, admin.company.name, payload.role, invite_url)
    # O link é exibido uma única vez; somente o hash fica no banco.
    return {"id": inv.id, "email": email, "role": payload.role, "invite_url": invite_url, "email_sent": email_sent}


@router.delete("/invitations/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    inv = db.get(Invitation, invite_id)
    if not inv or inv.company_id != admin.company_id:
        raise HTTPException(status_code=404, detail="Convite não encontrado.")
    db.delete(inv)
    db.commit()


@router.get("/audit-log")
def audit_log(admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).where(AuditLog.company_id == admin.company_id).order_by(AuditLog.id.desc()).limit(200)).all()
    names = {u.id: u.name for u in db.scalars(select(User).where(User.company_id == admin.company_id))}
    return [{"id": r.id, "action": r.action, "detail": r.detail, "user": names.get(r.user_id, "Sistema"), "created_at": r.created_at} for r in rows]
