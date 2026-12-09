from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps import audit, current_user, require_role
from app.models import Integration, User, utcnow
from app.plans import enforce_limit
from app.schemas import IntegrationIn, IntegrationView
from app.webhooks import WebhookError, send_webhook

router = APIRouter(prefix="/api/v1/integrations", tags=["Integrações"])


def view(row: Integration) -> IntegrationView:
    return IntegrationView.model_validate(row).model_copy(update={"has_secret": bool(row.secret)})


def get_integration(db: Session, user: User, integration_id: int) -> Integration:
    row = db.get(Integration, integration_id)
    if not row or row.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Integração não encontrada.")
    return row


@router.get("", response_model=list[IntegrationView])
def list_integrations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [view(r) for r in db.scalars(select(Integration).where(Integration.company_id == user.company_id).order_by(Integration.name))]


@router.post("", response_model=IntegrationView, status_code=201)
def create_integration(payload: IntegrationIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    enforce_limit(db, user.company, "integrations")
    row = Integration(company_id=user.company_id, kind="webhook", **payload.model_dump())
    db.add(row)
    audit(db, user, "integration.created", payload.name)
    db.commit()
    db.refresh(row)
    return view(row)


@router.put("/{integration_id}", response_model=IntegrationView)
def update_integration(integration_id: int, payload: IntegrationIn, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    row = get_integration(db, user, integration_id)
    data = payload.model_dump()
    if not data["secret"]:
        data.pop("secret")  # vazio = manter o segredo atual
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return view(row)


@router.delete("/{integration_id}", status_code=204)
def delete_integration(integration_id: int, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    row = get_integration(db, user, integration_id)
    audit(db, user, "integration.deleted", row.name)
    db.delete(row)
    db.commit()


@router.post("/{integration_id}/test")
def test_integration(integration_id: int, user: User = Depends(require_role("manager")), db: Session = Depends(get_db)):
    row = get_integration(db, user, integration_id)
    try:
        code, _ = send_webhook(row.url, row.secret, {"event": "smartflow.test", "company_id": user.company_id, "sent_at": utcnow()})
        row.last_status = f"HTTP {code}"
        ok = 200 <= code < 300
    except WebhookError as exc:
        row.last_status, ok = str(exc), False
    db.commit()
    return {"ok": ok, "status": row.last_status}
