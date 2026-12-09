from datetime import datetime, timezone
import hashlib
import hmac
import json
import time
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.deps import audit, current_user, require_role
from app.models import Company, Subscription, User
from app.plans import get_subscription
from app.schemas import CheckoutRequest

router = APIRouter(prefix="/api/v1/billing", tags=["Cobrança (Stripe)"])
STRIPE_API = "https://api.stripe.com/v1"
STRIPE_STATUS_MAP = {"active": "active", "trialing": "trial", "past_due": "past_due", "unpaid": "suspended", "canceled": "suspended"}


def price_map() -> dict[str, str]:
    prices: dict[str, str] = {}
    if settings.stripe_price_pro:
        prices["pro"] = settings.stripe_price_pro
    if settings.stripe_price_enterprise:
        prices["enterprise"] = settings.stripe_price_enterprise
    return prices


def plan_from_price(price_id: str | None) -> str | None:
    if not price_id:
        return None
    for plan, pid in price_map().items():
        if pid == price_id:
            return plan
    return None


def stripe_post(path: str, data: dict[str, str]) -> dict:
    try:
        r = httpx.post(f"{STRIPE_API}{path}", data=data, timeout=20,
                       headers={"Authorization": f"Bearer {settings.stripe_secret_key}"})
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Erro no Stripe ({exc.response.status_code}).")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Não foi possível contatar o Stripe.")


def verify_stripe_signature(payload: bytes, sig_header: str, secret: str, tolerance_seconds: int = 300) -> bool:
    if not sig_header or not secret:
        return False
    timestamp = None
    signatures: list[str] = []
    for part in sig_header.split(","):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        if k == "t":
            timestamp = v
        elif k == "v1":
            signatures.append(v)
    if not timestamp or not signatures:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - ts) > tolerance_seconds:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in signatures)


@router.get("/status")
def billing_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = get_subscription(db, user.company)
    return {
        "configured": settings.stripe_configured,
        "available_plans": list(price_map().keys()) if settings.stripe_configured else [],
        "has_customer": bool(sub.stripe_customer_id),
    }


@router.post("/checkout")
def create_checkout(payload: CheckoutRequest, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if not settings.stripe_configured:
        raise HTTPException(status_code=503, detail="Cobrança Stripe não configurada no servidor.")
    price_id = price_map().get(payload.plan)
    if not price_id:
        raise HTTPException(status_code=400, detail=f"Preço Stripe não configurado para o plano {payload.plan}.")
    sub = get_subscription(db, user.company)
    base = settings.public_app_url.rstrip("/")
    form = {
        "mode": "subscription",
        "line_items[0][price]": price_id,
        "line_items[0][quantity]": "1",
        "client_reference_id": str(user.company_id),
        "metadata[company_id]": str(user.company_id),
        "metadata[plan]": payload.plan,
        "subscription_data[metadata][company_id]": str(user.company_id),
        "subscription_data[metadata][plan]": payload.plan,
        "success_url": f"{base}/?billing=success",
        "cancel_url": f"{base}/?billing=cancel",
    }
    if sub.stripe_customer_id:
        form["customer"] = sub.stripe_customer_id
    else:
        form["customer_email"] = user.email
    session = stripe_post("/checkout/sessions", form)
    return {"checkout_url": session["url"]}


@router.post("/portal")
def create_portal(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if not settings.stripe_configured:
        raise HTTPException(status_code=503, detail="Cobrança Stripe não configurada no servidor.")
    sub = get_subscription(db, user.company)
    if not sub.stripe_customer_id:
        raise HTTPException(status_code=400, detail="Esta empresa ainda não possui assinatura no Stripe.")
    session = stripe_post("/billing_portal/sessions", {
        "customer": sub.stripe_customer_id,
        "return_url": f"{settings.public_app_url.rstrip('/')}/",
    })
    return {"portal_url": session["url"]}


def _find_subscription(db: Session, obj: dict) -> Subscription | None:
    meta = obj.get("metadata") or {}
    company_id = meta.get("company_id") or obj.get("client_reference_id")
    if company_id and str(company_id).isdigit():
        company = db.get(Company, int(company_id))
        if company:
            return get_subscription(db, company)
    stripe_sub_id = obj.get("subscription") or (obj.get("id") if str(obj.get("id", "")).startswith("sub_") else None)
    if stripe_sub_id:
        sub = db.scalar(select(Subscription).where(Subscription.stripe_subscription_id == stripe_sub_id))
        if sub:
            return sub
    customer_id = obj.get("customer")
    if customer_id:
        return db.scalar(select(Subscription).where(Subscription.stripe_customer_id == customer_id))
    return None


@router.post("/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    if not settings.stripe_webhook_secret:
        raise HTTPException(status_code=503, detail="Webhook Stripe não configurado.")
    raw_body = await request.body()
    sig = request.headers.get("stripe-signature", "")
    if not verify_stripe_signature(raw_body, sig, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="Assinatura Stripe inválida.")
    try:
        event = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Payload JSON inválido.")

    event_type = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}
    sub = _find_subscription(db, obj)
    if not sub:
        return {"received": True, "ignored": True}

    if event_type == "checkout.session.completed":
        plan = (obj.get("metadata") or {}).get("plan")
        if plan in ("pro", "enterprise"):
            sub.plan = plan
        sub.status = "active"
        if obj.get("customer"):
            sub.stripe_customer_id = str(obj["customer"])
        if obj.get("subscription"):
            sub.stripe_subscription_id = str(obj["subscription"])
        audit(db, None, "billing.checkout_completed", f"{sub.plan}", company_id=sub.company_id)
        db.commit()
    elif event_type == "customer.subscription.updated":
        stripe_status = obj.get("status", "")
        if stripe_status in STRIPE_STATUS_MAP:
            sub.status = STRIPE_STATUS_MAP[stripe_status]
        period_end = obj.get("current_period_end")
        if isinstance(period_end, (int, float)):
            sub.current_period_end = datetime.fromtimestamp(period_end, tz=timezone.utc).date()
        items = ((obj.get("items") or {}).get("data") or [])
        price_id = ((items[0].get("price") or {}).get("id")) if items else None
        matched_plan = plan_from_price(price_id) or (obj.get("metadata") or {}).get("plan")
        if matched_plan in ("free", "pro", "enterprise"):
            sub.plan = matched_plan
        if obj.get("id"):
            sub.stripe_subscription_id = str(obj["id"])
        audit(db, None, "billing.subscription_updated", f"{sub.plan}/{sub.status}", company_id=sub.company_id)
        db.commit()
    elif event_type == "customer.subscription.deleted":
        sub.plan = "free"
        sub.status = "active"
        sub.stripe_subscription_id = ""
        sub.current_period_end = None
        audit(db, None, "billing.subscription_canceled", "downgrade para free", company_id=sub.company_id)
        db.commit()
    elif event_type == "invoice.payment_failed":
        sub.status = "past_due"
        audit(db, None, "billing.payment_failed", str(obj.get("id", "")), company_id=sub.company_id)
        db.commit()

    return {"received": True}
