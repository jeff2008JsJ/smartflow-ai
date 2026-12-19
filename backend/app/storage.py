import uuid
from contextlib import contextmanager
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp
from fastapi import HTTPException, UploadFile
from app.config import settings


def stage_company_uploads(company_id: int):
    root = Path(settings.upload_dir)
    paths = [root / kind / str(company_id) for kind in ("documents", "logos", "pickup_proofs")]
    return stage_uploads(paths)


@contextmanager
def stage_uploads(paths):
    paths = [path for path in paths if path.exists() or path.is_symlink()]
    if not paths:
        yield
        return

    staging = Path(mkdtemp(prefix=".deletion-", dir=settings.upload_dir))
    moved = []
    try:
        for index, path in enumerate(paths):
            target = staging / str(index)
            path.rename(target)
            moved.append((path, target))
        yield
    except BaseException:
        for path, target in reversed(moved):
            target.rename(path)
        staging.rmdir()
        raise
    else:
        rmtree(staging)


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
