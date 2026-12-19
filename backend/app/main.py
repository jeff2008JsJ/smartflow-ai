import asyncio
import contextlib
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Boolean, inspect, select, text
from app.config import settings
from app.database import Base, SessionLocal, engine
from app import models  # noqa: F401 - registra os modelos SQLAlchemy
from app.models import Company, PlatformAdmin, Subscription, User
from app.alerts import router as alerts_router
from app.auth import router as auth_router
from app.automations import router as automations_router, scheduler_loop
from app.assistant import router as assistant_router
from app.billing import router as billing_router
from app.branding import router as branding_router
from app.diagnostics import router as diagnostics_router
from app.documents import router as documents_router
from app.email_inbox import router as email_inbox_router
from app.integrations import router as integrations_router
from app.nfe import router as nfe_router
from app.nfe_replies import router as nfe_replies_router
from app.pickups import public_router as public_pickups_router, router as pickups_router
from app.platform import router as platform_router
from app.processes import router as processes_router
from app.reports import router as reports_router
from app.users import router as users_router

VERSION = "0.6.0"


def upgrade_existing_data() -> None:
    """Prepara bancos criados nas versões 0.2–0.6 sem apagar dados (só cria tabelas/colunas/linhas novas)."""
    insp = inspect(engine)
    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "token_version" not in user_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0"))
    sub_cols = {c["name"] for c in insp.get_columns("subscriptions")}
    for col, col_len in (
        ("stripe_customer_id", 120),
        ("stripe_subscription_id", 120),
        ("asaas_customer_id", 120),
        ("asaas_subscription_id", 120),
        ("billing_provider", 20),
    ):
        if col not in sub_cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE subscriptions ADD COLUMN {col} VARCHAR({col_len}) NOT NULL DEFAULT ''"))
    alert_cols = {c["name"] for c in insp.get_columns("company_alert_configs")}
    bool_type = Boolean().compile(dialect=engine.dialect)
    for name, definition in (("notify_pickup_overdue", f"{bool_type} NOT NULL DEFAULT TRUE"),
                             ("pickup_sla_hours", "INTEGER NOT NULL DEFAULT 24")):
        if name not in alert_cols:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE company_alert_configs ADD COLUMN {name} {definition}"))
    with SessionLocal() as db:
        if not db.scalar(select(PlatformAdmin.id)):
            first = db.scalar(select(User).where(User.role == "admin").order_by(User.id))
            if first:
                db.add(PlatformAdmin(user_id=first.id))
                db.flush()
        owner_company = db.scalar(select(User.company_id).join(PlatformAdmin, PlatformAdmin.user_id == User.id))
        for company in db.scalars(select(Company).where(~Company.subscription.has())):
            db.add(Subscription(company_id=company.id, plan="enterprise" if company.id == owner_company else "free", status="active"))
        db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    upgrade_existing_data()
    task = asyncio.create_task(scheduler_loop()) if settings.scheduler_enabled else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title=settings.app_name, version=VERSION, description="API da plataforma empresarial SmartFlow AI.", lifespan=lifespan,
              docs_url=None if settings.is_production else "/docs", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                   allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if not request.url.path.startswith("/docs"):
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if request.url.path.startswith("/api/v1/auth/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.is_production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


for r in (auth_router, alerts_router, branding_router, users_router, processes_router, integrations_router, automations_router,
          documents_router, email_inbox_router, assistant_router, nfe_router, nfe_replies_router, pickups_router, reports_router,
          public_pickups_router, platform_router, billing_router, diagnostics_router):
    app.include_router(r)


@app.get("/health", tags=["Sistema"])
def health():
    return {"status": "ok", "application": settings.app_name, "version": VERSION}


@app.get("/api/v1/modules", tags=["Plataforma"])
def list_modules():
    names = [("dashboard", "Dashboard"), ("automations", "Automações"), ("documents", "Documentos e planilhas"),
             ("assistant", "Assistente de IA"), ("integrations", "Integrações"), ("processes", "Gestão de processos"), ("reports", "Relatórios")]
    return {"modules": [{"id": i, "name": n, "status": "available"} for i, n in names]}
