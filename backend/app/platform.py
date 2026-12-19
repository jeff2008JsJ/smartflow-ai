from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session
from app import models
from app.company_modules import RPTG_NFE_PRESET, get_company_config, save_company_config
from app.database import get_db
from app.demo import DEMO_USER_EMAIL
from app.deps import audit, current_user, platform_admin, require_role
from app.models import Company, Subscription, User
from app.plans import PLANS, get_subscription, usage
from app.schemas import ClientCreate, CompanyDelete, SubscriptionUpdate
from app.security import hash_password
from app.storage import stage_company_uploads

router = APIRouter(prefix="/api/v1", tags=["Administração SaaS"])


class CompanyModulesUpdate(BaseModel):
    enabled_modules: dict[str, bool] | None = None
    nfe_config: dict[str, Any] | None = None


def company_view(db: Session, company: Company) -> dict:
    sub = get_subscription(db, company)
    cfg = get_company_config(db, company.id)
    billing_provider = sub.billing_provider or (
        "asaas" if sub.asaas_subscription_id else ("stripe" if sub.stripe_subscription_id else "")
    )
    return {"id": company.id, "name": company.name, "created_at": company.created_at, "plan": sub.plan, "plan_name": PLANS[sub.plan]["name"],
            "status": sub.status, "current_period_end": sub.current_period_end, "notes": sub.notes,
            "billing_provider": billing_provider,
            "limits": PLANS[sub.plan]["limits"], "usage": usage(db, company.id),
            "enabled_modules": cfg["enabled_modules"], "nfe_config": cfg["nfe_config"]}


@router.get("/plans")
def list_plans():
    return [{"id": k, **v} for k, v in PLANS.items()]


@router.get("/company/subscription")
def my_subscription(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return company_view(db, user.company)


@router.get("/company/modules")
def my_company_modules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {**get_company_config(db, user.company_id), "rptg_preset": RPTG_NFE_PRESET}


@router.put("/company/modules")
def update_my_company_modules(payload: CompanyModulesUpdate, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    cfg = save_company_config(db, user.company_id, nfe_config=payload.nfe_config)
    audit(db, user, "company.nfe_config_updated")
    db.commit()
    return {**cfg, "rptg_preset": RPTG_NFE_PRESET}


@router.put("/platform/companies/{company_id}/modules")
def update_company_modules(company_id: int, payload: CompanyModulesUpdate, admin: User = Depends(platform_admin), db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    save_company_config(db, company.id, enabled_modules=payload.enabled_modules, nfe_config=payload.nfe_config)
    audit(db, admin, "platform.modules_updated", str(payload.enabled_modules or {}), company_id=company.id)
    db.commit()
    return company_view(db, company)


def demo_company_id(db: Session) -> int | None:
    return db.scalar(select(User.company_id).where(User.email == DEMO_USER_EMAIL))


@router.get("/platform/companies")
def list_companies(admin: User = Depends(platform_admin), db: Session = Depends(get_db)):
    protected_ids = {admin.company_id, demo_company_id(db)}
    return [{**company_view(db, c), "can_delete": c.id not in protected_ids}
            for c in db.scalars(select(Company).order_by(Company.id))]


@router.post("/platform/companies", status_code=201)
def create_client(payload: ClientCreate, admin: User = Depends(platform_admin), db: Session = Depends(get_db)):
    email = payload.admin_email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Já existe uma conta com este e-mail.")
    company = Company(name=payload.company_name.strip(), subscription=Subscription(plan=payload.plan, status="active"))
    company.users.append(User(name=payload.admin_name.strip(), email=email, password_hash=hash_password(payload.admin_password), role="admin"))
    db.add(company)
    db.flush()
    audit(db, admin, "platform.client_created", f"{company.name} ({payload.plan})", company_id=company.id)
    db.commit()
    db.refresh(company)
    return company_view(db, company)


def delete_company_data(db: Session, company_id: int) -> None:
    users = select(User.id).where(User.company_id == company_id)
    documents = select(models.Document.id).where(models.Document.company_id == company_id)
    automations = select(models.Automation.id).where(models.Automation.company_id == company_id)
    db.execute(delete(models.AutomationRun).where(or_(
        models.AutomationRun.company_id == company_id,
        models.AutomationRun.automation_id.in_(automations),
    )))
    for model in (models.PasswordResetToken, models.PlatformAdmin):
        db.execute(delete(model).where(model.user_id.in_(users)))

    for model in (models.PickupEvent, models.CarrierPickup, models.Carrier, models.NfeEmailReply, models.NfeValidation,
                  models.AIMessage, models.AlertDeliveryLog, models.AuditLog, models.Automation,
                  models.CompanyAlertConfig, models.CompanyBranding, models.CompanyModuleConfig,
                  models.EmailInboxConfig, models.EmailIngestLog, models.Integration,
                  models.Invitation, models.Process, Subscription):
        db.execute(delete(model).where(model.company_id == company_id))

    for column, parent_ids in (
        (models.EmailInboxConfig.workbook_document_id, documents),
        (models.AIMessage.user_id, users),
        (models.AuditLog.user_id, users),
        (models.Automation.created_by, users),
        (models.Document.uploaded_by, users),
        (models.Invitation.created_by, users),
        (models.Process.created_by, users),
        (models.Process.owner_id, users),
    ):
        db.execute(update(column.class_).where(column.in_(parent_ids)).values({column: None}))

    db.execute(delete(models.Document).where(models.Document.company_id == company_id))
    db.execute(delete(User).where(User.company_id == company_id))
    db.execute(delete(Company).where(Company.id == company_id))


@router.delete("/platform/companies/{company_id}", status_code=204)
def delete_company(company_id: int, payload: CompanyDelete, admin: User = Depends(platform_admin), db: Session = Depends(get_db)):
    company = db.get(Company, company_id, with_for_update=True)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    if company.id == admin.company_id:
        raise HTTPException(status_code=400, detail="Você não pode excluir a empresa da administração da plataforma.")
    if company.id == demo_company_id(db):
        raise HTTPException(status_code=400, detail="Você não pode excluir a empresa de demonstração.")
    if payload.company_name != company.name:
        raise HTTPException(status_code=400, detail="O nome informado não corresponde ao nome da empresa.")

    audit(db, admin, "platform.company_deleted", f"{company.id}: {company.name}")
    delete_company_data(db, company_id)
    db.flush()
    with stage_company_uploads(company_id):
        db.commit()


@router.put("/platform/companies/{company_id}/subscription")
def update_subscription(company_id: int, payload: SubscriptionUpdate, admin: User = Depends(platform_admin), db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    if company.id == admin.company_id and payload.status == "suspended":
        raise HTTPException(status_code=400, detail="Você não pode suspender a empresa da administração da plataforma.")
    sub = get_subscription(db, company)
    for key, value in payload.model_dump().items():
        setattr(sub, key, value)
    audit(db, admin, "platform.subscription_updated", f"{payload.plan}/{payload.status}", company_id=company.id)
    db.commit()
    return company_view(db, company)
