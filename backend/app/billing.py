from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.demo import is_demo_user
from app.deps import audit, current_user, require_role
from app.models import Company, Subscription, User
from app.plans import PLANS, get_subscription
from app.schemas import CheckoutRequest

router = APIRouter(prefix="/api/v1/billing", tags=["Cobrança (Stripe e Asaas)"])
STRIPE_API = "https://api.stripe.com/v1"
STRIPE_STATUS_MAP = {
    "active": "active",
    "trialing": "trial",
    "past_due": "past_due",
    "unpaid": "suspended",
    "canceled": "suspended",
}


class AsaasCheckoutRequest(BaseModel):
    plan: Literal["pro", "enterprise"]
    billing_type: Literal["UNDEFINED", "PIX", "BOLETO", "CREDIT_CARD"] = "UNDEFINED"
    cpf_cnpj: str = Field(default="", max_length=25)


def price_map() -> dict[str, str]:
    prices: dict[str, str] = {}
    if settings.stripe_price_pro:
        prices["pro"] = settings.stripe_price_pro
    if settings.stripe_price_enterprise:
        prices["enterprise"] = settings.stripe_price_enterprise
    return prices


def asaas_price_map() -> dict[str, float]:
    prices: dict[str, float] = {}
    if settings.asaas_price_pro_brl > 0:
        prices["pro"] = round(float(settings.asaas_price_pro_brl), 2)
    if settings.asaas_price_enterprise_brl > 0:
        prices["enterprise"] = round(float(settings.asaas_price_enterprise_brl), 2)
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
        r = httpx.post(
            f"{STRIPE_API}{path}",
            data=data,
            timeout=20,
            headers={"Authorization": f"Bearer {settings.stripe_secret_key}"},
        )
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"Erro no Stripe ({exc.response.status_code}).")
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Não foi possível contatar o Stripe.")


def asaas_request(method: str, path: str, json_body: dict | None = None, params: dict | None = None) -> dict:
    url = f"{settings.asaas_base_url}{path}"
    headers = {
        "access_token": settings.asaas_api_key,
        "Content-Type": "application/json",
        "User-Agent": "SmartFlow-AI-Billing/1.0",
    }
    try:
        r = httpx.request(method, url, json=json_body, params=params, headers=headers, timeout=20)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as exc:
        detail = ""
        try:
            errs = exc.response.json().get("errors") or []
            if errs and isinstance(errs, list):
                detail = "; ".join(str(e.get("description") or "") for e in errs if isinstance(e, dict))
        except Exception:  # noqa: BLE001
            pass
        msg = f"Erro no Asaas ({exc.response.status_code})" + (f": {detail[:240]}" if detail else ".")
        raise HTTPException(status_code=502, detail=msg)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Não foi possível contatar o Asaas.")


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


def _clean_digits(value: str) -> str:
    return re.sub(r"\D+", "", value or "")


def _parse_asaas_external_ref(ext_ref: str | None) -> tuple[int | None, str | None]:
    if not ext_ref:
        return None, None
    m_comp = re.search(r"company:(\d+)", str(ext_ref))
    m_plan = re.search(r"plan:(free|pro|enterprise)", str(ext_ref))
    comp_id = int(m_comp.group(1)) if m_comp else None
    plan = m_plan.group(1) if m_plan else None
    return comp_id, plan


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


@router.get("/status")
def billing_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = get_subscription(db, user.company)
    stripe_plans = list(price_map().keys()) if settings.stripe_configured else []
    asaas_prices = asaas_price_map()
    asaas_plans = list(asaas_prices.keys()) if settings.asaas_configured else []
    active_provider = sub.billing_provider or (
        "asaas" if sub.asaas_subscription_id else ("stripe" if sub.stripe_subscription_id else "")
    )
    return {
        "configured": settings.stripe_configured,
        "available_plans": stripe_plans,
        "has_customer": bool(sub.stripe_customer_id),
        "any_configured": settings.stripe_configured or settings.asaas_configured,
        "active_provider": active_provider,
        "stripe": {
            "configured": settings.stripe_configured,
            "available_plans": stripe_plans,
            "has_customer": bool(sub.stripe_customer_id),
            "webhook_configured": bool(settings.stripe_webhook_secret),
        },
        "asaas": {
            "configured": settings.asaas_configured,
            "environment": "production" if settings.asaas_environment.lower().strip() == "production" else "sandbox",
            "available_plans": asaas_plans,
            "prices_brl": asaas_prices,
            "has_customer": bool(sub.asaas_customer_id),
            "has_subscription": bool(sub.asaas_subscription_id),
            "webhook_configured": bool(settings.asaas_webhook_token),
        },
    }


@router.post("/checkout")
def create_checkout(payload: CheckoutRequest, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Checkout desabilitado no modo demonstração.")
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
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Portal de cobrança desabilitado no modo demonstração.")
    if not settings.stripe_configured:
        raise HTTPException(status_code=503, detail="Cobrança Stripe não configurada no servidor.")
    sub = get_subscription(db, user.company)
    if not sub.stripe_customer_id:
        raise HTTPException(status_code=400, detail="Esta empresa ainda não possui assinatura no Stripe.")
    session = stripe_post(
        "/billing_portal/sessions",
        {
            "customer": sub.stripe_customer_id,
            "return_url": f"{settings.public_app_url.rstrip('/')}/",
        },
    )
    return {"portal_url": session["url"]}


@router.post("/asaas/checkout")
def create_asaas_checkout(
    payload: AsaasCheckoutRequest,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Checkout Asaas desabilitado no modo demonstração.")
    if not settings.asaas_configured:
        raise HTTPException(status_code=503, detail="Cobrança Asaas não configurada no servidor.")
    prices = asaas_price_map()
    value_brl = prices.get(payload.plan)
    if not value_brl:
        raise HTTPException(status_code=400, detail=f"Valor em reais não configurado para o plano {payload.plan}.")

    cpf_cnpj = _clean_digits(payload.cpf_cnpj)
    if cpf_cnpj and len(cpf_cnpj) not in (11, 14):
        raise HTTPException(status_code=422, detail="CPF/CNPJ deve ter 11 (CPF) ou 14 (CNPJ) dígitos.")

    sub = get_subscription(db, user.company)
    customer_id = sub.asaas_customer_id
    if not customer_id:
        cust_payload: dict = {
            "name": user.company.name[:120],
            "email": user.email,
            "externalReference": f"company:{user.company_id}",
        }
        if cpf_cnpj:
            cust_payload["cpfCnpj"] = cpf_cnpj
        customer = asaas_request("POST", "/customers", json_body=cust_payload)
        customer_id = str(customer.get("id") or "")
        if not customer_id:
            raise HTTPException(status_code=502, detail="Asaas não retornou o identificador do cliente.")
        sub.asaas_customer_id = customer_id

    next_due = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
    plan_name = PLANS.get(payload.plan, {}).get("name", payload.plan.title())
    sub_payload = {
        "customer": customer_id,
        "billingType": payload.billing_type,
        "value": value_brl,
        "nextDueDate": next_due,
        "cycle": "MONTHLY",
        "description": f"SmartFlow AI — Plano {plan_name} (assinatura mensal)",
        "externalReference": f"company:{user.company_id}:plan:{payload.plan}",
    }
    created_sub = asaas_request("POST", "/subscriptions", json_body=sub_payload)
    asaas_sub_id = str(created_sub.get("id") or "")
    if not asaas_sub_id:
        raise HTTPException(status_code=502, detail="Asaas não retornou o identificador da assinatura.")

    checkout_url = str(created_sub.get("invoiceUrl") or created_sub.get("paymentLink") or "")
    payment_id = ""
    if not checkout_url:
        payments = asaas_request("GET", f"/subscriptions/{asaas_sub_id}/payments")
        items = payments.get("data") if isinstance(payments, dict) else []
        if items and isinstance(items, list):
            first = items[0]
            payment_id = str(first.get("id") or "")
            checkout_url = str(first.get("invoiceUrl") or first.get("bankSlipUrl") or "")

    sub.asaas_subscription_id = asaas_sub_id
    sub.billing_provider = "asaas"
    audit(
        db,
        user,
        "billing.asaas_checkout_created",
        f"{payload.plan} ({payload.billing_type}, R$ {value_brl:.2f})",
    )
    db.commit()

    return {
        "checkout_url": checkout_url,
        "subscription_id": asaas_sub_id,
        "payment_id": payment_id,
        "billing_type": payload.billing_type,
        "value_brl": value_brl,
        "environment": "production" if settings.asaas_environment.lower().strip() == "production" else "sandbox",
    }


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


def _find_asaas_subscription(db: Session, payment: dict, subscription_obj: dict) -> tuple[Subscription | None, str | None]:
    ext_ref = payment.get("externalReference") or subscription_obj.get("externalReference") or ""
    comp_id, plan = _parse_asaas_external_ref(ext_ref)
    if comp_id:
        company = db.get(Company, comp_id)
        if company:
            return get_subscription(db, company), plan

    asaas_sub_id = payment.get("subscription") or subscription_obj.get("id")
    if asaas_sub_id:
        sub = db.scalar(select(Subscription).where(Subscription.asaas_subscription_id == str(asaas_sub_id)))
        if sub:
            return sub, plan

    customer_id = payment.get("customer") or subscription_obj.get("customer")
    if customer_id:
        sub = db.scalar(select(Subscription).where(Subscription.asaas_customer_id == str(customer_id)))
        if sub:
            return sub, plan

    return None, plan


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
        sub.billing_provider = "stripe"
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
        items = (obj.get("items") or {}).get("data") or []
        price_id = ((items[0].get("price") or {}).get("id")) if items else None
        matched_plan = plan_from_price(price_id) or (obj.get("metadata") or {}).get("plan")
        if matched_plan in ("free", "pro", "enterprise"):
            sub.plan = matched_plan
        if obj.get("id"):
            sub.stripe_subscription_id = str(obj["id"])
        sub.billing_provider = "stripe"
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


@router.post("/asaas/webhook")
async def asaas_webhook(request: Request, db: Session = Depends(get_db)):
    if not settings.asaas_webhook_token:
        raise HTTPException(status_code=503, detail="Webhook Asaas não configurado.")
    token = request.headers.get("asaas-access-token", "")
    if not token or not hmac.compare_digest(token, settings.asaas_webhook_token):
        raise HTTPException(status_code=401, detail="Token de webhook Asaas inválido.")
    try:
        event = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Payload JSON inválido.")
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Payload JSON inválido.")

    event_type = str(event.get("event") or "").upper()
    payment = event.get("payment") if isinstance(event.get("payment"), dict) else {}
    subscription_obj = event.get("subscription") if isinstance(event.get("subscription"), dict) else {}

    sub, ref_plan = _find_asaas_subscription(db, payment, subscription_obj)
    if not sub:
        return {"received": True, "ignored": True}

    if payment.get("customer"):
        sub.asaas_customer_id = str(payment["customer"])
    elif subscription_obj.get("customer"):
        sub.asaas_customer_id = str(subscription_obj["customer"])

    if payment.get("subscription"):
        sub.asaas_subscription_id = str(payment["subscription"])
    elif subscription_obj.get("id"):
        sub.asaas_subscription_id = str(subscription_obj["id"])

    if event_type in ("PAYMENT_CONFIRMED", "PAYMENT_RECEIVED"):
        if ref_plan in ("pro", "enterprise"):
            sub.plan = ref_plan
        sub.status = "active"
        sub.billing_provider = "asaas"
        base_dt = _parse_iso_date(payment.get("dueDate")) or datetime.now(timezone.utc).date()
        sub.current_period_end = base_dt + timedelta(days=30)
        audit(db, None, "billing.asaas_payment_confirmed", f"{sub.plan} ({payment.get('billingType', '')})", company_id=sub.company_id)
        db.commit()
    elif event_type == "PAYMENT_OVERDUE":
        sub.status = "past_due"
        sub.billing_provider = "asaas"
        audit(db, None, "billing.asaas_payment_overdue", str(payment.get("id", "")), company_id=sub.company_id)
        db.commit()
    elif event_type in ("SUBSCRIPTION_DELETED", "SUBSCRIPTION_INACTIVATED", "PAYMENT_REFUNDED"):
        sub.plan = "free"
        sub.status = "active"
        sub.asaas_subscription_id = ""
        sub.current_period_end = None
        audit(db, None, "billing.asaas_subscription_canceled", f"{event_type} -> free", company_id=sub.company_id)
        db.commit()

    return {"received": True}
