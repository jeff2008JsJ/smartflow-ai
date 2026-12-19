from datetime import timezone
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
import jwt
from app.database import get_db
from app.models import AuditLog, PlatformAdmin, User
from app.security import decode_access_token

bearer = HTTPBearer(auto_error=False)
ROLES = ("admin", "manager", "member")
ROLE_LEVEL = {"member": 1, "manager": 2, "admin": 3}


def is_platform_admin(db: Session, user: User) -> bool:
    return db.scalar(select(PlatformAdmin.id).where(PlatformAdmin.user_id == user.id)) is not None


def authenticated_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not credentials:
        raise HTTPException(status_code=401, detail="Autenticação necessária.")
    try:
        claims = decode_access_token(credentials.credentials)
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Token inválido ou expirado.")
    user = db.get(User, user_id)
    if not user or user.company_id != claims.get("company_id"):
        raise HTTPException(status_code=401, detail="Usuário não encontrado.")
    created_at = user.created_at.replace(tzinfo=timezone.utc) if user.created_at.tzinfo is None else user.created_at
    issued_at = claims.get("iat")
    created_timestamp = created_at.timestamp()
    if (claims.get("tv") != user.token_version or not isinstance(issued_at, (int, float))
            or issued_at < (int(created_timestamp) if isinstance(issued_at, int) else created_timestamp)):
        raise HTTPException(status_code=401, detail="Sessão encerrada ou expirada.")
    return user


def current_user(user: User = Depends(authenticated_user), db: Session = Depends(get_db)) -> User:
    sub = user.company.subscription
    if sub and sub.status == "suspended" and not is_platform_admin(db, user):
        raise HTTPException(status_code=403, detail="A assinatura desta empresa está suspensa. Contate o suporte.")
    return user


def require_role(minimum: str):
    def checker(user: User = Depends(current_user)) -> User:
        if ROLE_LEVEL.get(user.role, 0) < ROLE_LEVEL[minimum]:
            raise HTTPException(status_code=403, detail="Seu perfil não tem permissão para esta ação.")
        return user
    return checker


def platform_admin(user: User = Depends(authenticated_user), db: Session = Depends(get_db)) -> User:
    if not is_platform_admin(db, user):
        raise HTTPException(status_code=403, detail="Acesso restrito à administração da plataforma.")
    return user


def audit(db: Session, user: User | None, action: str, detail: str = "", company_id: int | None = None) -> None:
    db.add(AuditLog(company_id=company_id if company_id is not None else (user.company_id if user else None),
                    user_id=user.id if user else None, action=action, detail=detail[:500]))
