from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import AIMessage, Automation, Company, Document, Integration, Subscription, User, utcnow

# None = ilimitado
PLANS: dict[str, dict] = {
    "free": {"name": "Gratuito", "price_brl": 0, "limits": {"users": 3, "automations": 5, "integrations": 2, "documents": 50, "storage_mb": 100, "ai_messages_month": 100}},
    "pro": {"name": "Profissional", "price_brl": 299, "limits": {"users": 20, "automations": 50, "integrations": 20, "documents": 2000, "storage_mb": 5120, "ai_messages_month": 3000}},
    "enterprise": {"name": "Enterprise", "price_brl": None, "limits": {"users": None, "automations": None, "integrations": None, "documents": None, "storage_mb": None, "ai_messages_month": None}},
}

LIMIT_LABELS = {"users": "usuários", "automations": "automações", "integrations": "integrações", "documents": "documentos",
                "storage_mb": "armazenamento (MB)", "ai_messages_month": "mensagens de IA no mês"}


def get_subscription(db: Session, company: Company) -> Subscription:
    if company.subscription is None:
        company.subscription = Subscription(plan="free", status="active")
        db.commit()
        db.refresh(company)
    return company.subscription


def usage(db: Session, company_id: int) -> dict:
    def count(model):
        return db.scalar(select(func.count()).select_from(model).where(model.company_id == company_id)) or 0
    month_start = utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    storage = db.scalar(select(func.coalesce(func.sum(Document.size_bytes), 0)).where(Document.company_id == company_id)) or 0
    return {
        "users": count(User), "automations": count(Automation), "integrations": count(Integration), "documents": count(Document),
        "storage_mb": round(storage / 1024 / 1024, 2),
        "ai_messages_month": db.scalar(select(func.count()).select_from(AIMessage).where(
            AIMessage.company_id == company_id, AIMessage.role == "user", AIMessage.created_at >= month_start)) or 0,
    }


def enforce_limit(db: Session, company: Company, key: str, adding: float = 1) -> None:
    sub = get_subscription(db, company)
    limit = PLANS.get(sub.plan, PLANS["free"])["limits"][key]
    if limit is None:
        return
    if usage(db, company.id)[key] + adding > limit:
        raise HTTPException(status_code=402, detail=f"Limite do plano {PLANS[sub.plan]['name']} atingido para {LIMIT_LABELS[key]} ({limit}). Faça upgrade do plano.")
