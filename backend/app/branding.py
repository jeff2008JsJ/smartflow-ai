import re
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps import audit, current_user, require_role
from app.models import CompanyBranding, User
from app.storage import company_dir, save_upload

router = APIRouter(prefix="/api/v1/company", tags=["Empresa e identidade visual"])
DEFAULTS = {"brand_name": "SmartFlow AI", "logo_url": "", "primary_color": "#173b65", "accent_color": "#287c87"}
LOGO_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


class BrandingUpdate(BaseModel):
    brand_name: str = Field(min_length=2, max_length=80)
    logo_url: str = Field(default="", max_length=500)
    primary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    accent_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")


def get_row(db: Session, company_id: int) -> CompanyBranding | None:
    return db.scalar(select(CompanyBranding).where(CompanyBranding.company_id == company_id))


def serialize(row: CompanyBranding | None, company_name: str) -> dict:
    data = {k: getattr(row, k) for k in DEFAULTS} if row else dict(DEFAULTS)
    return {"company_name": company_name, **data}


def _remove_local_logo(company_id: int, logo_url: str) -> None:
    prefix = f"/api/v1/company/logos/{company_id}/"
    if not logo_url.startswith(prefix):
        return
    name = logo_url[len(prefix):]
    if re.fullmatch(r"[0-9a-f]{32}\.(png|jpe?g|webp|gif)", name):
        (company_dir(company_id, "logos") / name).unlink(missing_ok=True)


@router.get("/branding")
def get_branding(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return serialize(get_row(db, user.company_id), user.company.name)


def _valid_image_bytes(data: bytes) -> bool:
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or data.startswith((b"GIF87a", b"GIF89a"))
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


@router.put("/branding")
def update_branding(payload: BrandingUpdate, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    values = {k: v.strip() for k, v in payload.model_dump().items()}
    if values["logo_url"] and not re.match(r"^(https?://|/api/v1/company/logos/)", values["logo_url"]):
        raise HTTPException(status_code=422, detail="O logotipo deve usar uma URL http(s) ou caminho de logo da plataforma.")
    row = get_row(db, user.company_id)
    old_logo = row.logo_url if row else ""
    if not row:
        row = CompanyBranding(company_id=user.company_id)
        db.add(row)
    for key, value in values.items():
        setattr(row, key, value)
    audit(db, user, "branding.updated", values["brand_name"])
    db.commit()
    db.refresh(row)
    if old_logo and old_logo != row.logo_url:
        _remove_local_logo(user.company_id, old_logo)
    return serialize(row, user.company.name)


@router.post("/branding/logo")
async def upload_logo(file: UploadFile = File(...), user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    stored, path, _, data = await save_upload(file, user.company_id, "logos", LOGO_EXT, max_mb=2)
    if not _valid_image_bytes(data):
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=415, detail="Conteúdo do arquivo não corresponde a uma imagem PNG, JPG, WEBP ou GIF válida.")
    row = get_row(db, user.company_id)
    old_logo = row.logo_url if row else ""
    if not row:
        row = CompanyBranding(company_id=user.company_id, **DEFAULTS)
        db.add(row)
    row.logo_url = f"/api/v1/company/logos/{user.company_id}/{stored}"
    audit(db, user, "branding.logo_uploaded", file.filename or "")
    db.commit()
    db.refresh(row)
    if old_logo and old_logo != row.logo_url:
        _remove_local_logo(user.company_id, old_logo)
    return serialize(row, user.company.name)


@router.get("/logos/{company_id}/{name}", include_in_schema=False)
def serve_logo(company_id: int, name: str):
    # Logotipos são públicos (aparecem na interface); o nome é aleatório e validado.
    if not re.fullmatch(r"[0-9a-f]{32}\.(png|jpe?g|webp|gif)", name):
        raise HTTPException(status_code=404)
    path = company_dir(company_id, "logos") / name
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})
