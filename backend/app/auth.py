import hashlib
import secrets
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.demo import ensure_demo_workspace, is_demo_user
from app.deps import audit, authenticated_user, current_user, is_platform_admin
from app.mailer import send_password_reset_email
from app.models import Company, Invitation, PasswordResetToken, PlatformAdmin, Subscription, User, utcnow
from app.plans import enforce_limit
from app.ratelimit import demo_limiter, login_limiter, reset_limiter
from app.schemas import (CompanyRegistration, ForgotPasswordRequest, InviteAccept, LoginRequest,
                         PasswordChange, ResetPasswordRequest, TokenResponse, UserView)
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["Autenticação"])


def user_view(db: Session, user: User) -> UserView:
    demo = is_demo_user(user)
    return UserView(id=user.id, company_id=user.company_id, company_name=user.company.name, name=user.name,
                    email=user.email, role=user.role, is_platform_admin=(False if demo else is_platform_admin(db, user)),
                    is_demo=demo)


def token_response(db: Session, user: User) -> TokenResponse:
    return TokenResponse(access_token=create_access_token(user.id, user.company_id, user.role, user.token_version), user=user_view(db, user))


@router.post("/register-company", response_model=TokenResponse, status_code=201)
def register_company(payload: CompanyRegistration, db: Session = Depends(get_db)):
    # Bootstrap: só fica aberto enquanto não existe nenhuma empresa. O primeiro usuário vira administrador da plataforma.
    if db.scalar(select(func.count()).select_from(Company)):
        raise HTTPException(status_code=403, detail="Cadastro inicial já realizado. Solicite um convite ao administrador.")
    company = Company(name=payload.company_name.strip(), subscription=Subscription(plan="enterprise", status="active"))
    user = User(name=payload.name.strip(), email=payload.email.lower().strip(), password_hash=hash_password(payload.password), role="admin")
    company.users.append(user)
    db.add(company)
    db.flush()
    db.add(PlatformAdmin(user_id=user.id))
    audit(db, user, "company.bootstrap", company.name)
    db.commit()
    db.refresh(user)
    return token_response(db, user)


@router.get("/bootstrap-status")
def bootstrap_status(db: Session = Depends(get_db)):
    return {"needs_setup": not db.scalar(select(func.count()).select_from(Company))}


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    key = f"{request.client.host if request.client else '-'}:{email}"
    if login_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 15 minutos e tente novamente.")
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        login_limiter.fail(key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="E-mail ou senha inválidos.")
    login_limiter.reset(key)
    current_user(user, db)
    return token_response(db, user)


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(request: Request, db: Session = Depends(get_db)):
    if not db.scalar(select(func.count()).select_from(Company)):
        raise HTTPException(status_code=403, detail="A plataforma ainda não foi inicializada.")
    key = f"demo:{request.client.host if request.client else '-'}"
    if demo_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas sessões de demonstração. Aguarde alguns minutos e tente novamente.")
    demo_limiter.fail(key)
    user = ensure_demo_workspace(db)
    audit(db, user, "demo.login")
    db.commit()
    return token_response(db, user)


@router.get("/me", response_model=UserView)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_view(db, user)


@router.post("/logout", status_code=204)
def logout(user: User = Depends(authenticated_user), db: Session = Depends(get_db)):
    if not is_demo_user(user):
        user.token_version += 1
    audit(db, user, "user.logout")
    db.commit()


@router.post("/change-password", response_model=TokenResponse)
def change_password(payload: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Alteração de senha desabilitada no modo demonstração.")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Senha atual incorreta.")
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    audit(db, user, "user.password_changed")
    db.commit()
    db.refresh(user)
    return token_response(db, user)


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    key = f"{request.client.host if request.client else '-'}:{email}"
    if reset_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas solicitações. Aguarde 15 minutos e tente novamente.")
    reset_limiter.fail(key)
    user = db.scalar(select(User).where(User.email == email))
    if user and not is_demo_user(user) and settings.smtp_configured:
        raw_token = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(
            user_id=user.id,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            expires_at=utcnow() + timedelta(hours=1),
        ))
        audit(db, user, "user.password_reset_requested")
        db.commit()
        reset_url = f"{settings.public_app_url.rstrip('/')}/?redefinir={raw_token}"
        send_password_reset_email(user.email, user.name, reset_url)
    return {"message": "Se o e-mail estiver cadastrado, enviaremos as instruções de recuperação.",
            "smtp_configured": settings.smtp_configured}


@router.post("/reset-password", status_code=204)
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    key = f"reset:{request.client.host if request.client else '-'}"
    if reset_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 15 minutos e tente novamente.")
    row = db.scalar(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == hashlib.sha256(payload.token.encode()).hexdigest()
    ))
    expires = row.expires_at if row else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=utcnow().tzinfo)
    if not row or row.used_at or expires < utcnow():
        reset_limiter.fail(key)
        raise HTTPException(status_code=400, detail="Link de redefinição inválido, expirado ou já utilizado.")
    user = db.get(User, row.user_id)
    if not user:
        reset_limiter.fail(key)
        raise HTTPException(status_code=400, detail="Usuário não encontrado.")
    reset_limiter.reset(key)
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    row.used_at = utcnow()
    audit(db, user, "user.password_reset_completed")
    db.commit()


def find_invite(db: Session, token: str) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == hashlib.sha256(token.encode()).hexdigest()))
    expires = inv.expires_at if inv else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=utcnow().tzinfo)
    if not inv or inv.accepted_at or expires < utcnow():
        raise HTTPException(status_code=400, detail="Convite inválido, expirado ou já utilizado.")
    return inv


@router.get("/invite/{token}")
def invite_info(token: str, request: Request, db: Session = Depends(get_db)):
    key = f"invite:{request.client.host if request.client else '-'}"
    if reset_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 15 minutos e tente novamente.")
    try:
        inv = find_invite(db, token)
    except HTTPException:
        reset_limiter.fail(key)
        raise
    return {"email": inv.email, "role": inv.role, "company_name": db.get(Company, inv.company_id).name}


@router.post("/accept-invite", response_model=TokenResponse, status_code=201)
def accept_invite(payload: InviteAccept, request: Request, db: Session = Depends(get_db)):
    key = f"invite:{request.client.host if request.client else '-'}"
    if reset_limiter.blocked(key):
        raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde 15 minutos e tente novamente.")
    try:
        inv = find_invite(db, payload.token)
    except HTTPException:
        reset_limiter.fail(key)
        raise
    if db.scalar(select(User.id).where(User.email == inv.email)):
        raise HTTPException(status_code=409, detail="Já existe uma conta com este e-mail.")
    company = db.get(Company, inv.company_id)
    if company.subscription and company.subscription.status == "suspended":
        raise HTTPException(status_code=403, detail="A assinatura desta empresa está suspensa. Contate o suporte.")
    enforce_limit(db, company, "users")
    user = User(company_id=inv.company_id, name=payload.name.strip(), email=inv.email,
                password_hash=hash_password(payload.password), role=inv.role)
    db.add(user)
    inv.accepted_at = utcnow()
    db.flush()
    audit(db, user, "user.invite_accepted", inv.email)
    db.commit()
    db.refresh(user)
    return token_response(db, user)
