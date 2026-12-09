import uuid
from pathlib import Path
from fastapi import HTTPException, UploadFile
from app.config import settings


def company_dir(company_id: int, kind: str) -> Path:
    path = Path(settings.upload_dir) / kind / str(company_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


async def save_upload(file: UploadFile, company_id: int, kind: str, allowed_ext: set[str], max_mb: int | None = None) -> tuple[str, Path, int, bytes]:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in allowed_ext:
        raise HTTPException(status_code=415, detail=f"Tipo de arquivo não permitido. Use: {', '.join(sorted(allowed_ext))}.")
    limit = (max_mb or settings.max_upload_mb) * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"Arquivo maior que {max_mb or settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(status_code=400, detail="Arquivo vazio.")
    stored = f"{uuid.uuid4().hex}{ext}"
    path = company_dir(company_id, kind) / stored
    path.write_bytes(data)
    return stored, path, len(data), data
