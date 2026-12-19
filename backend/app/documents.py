import csv
import html
import io
import re
import zipfile
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.deps import ROLE_LEVEL, audit, current_user, require_role
from app.models import Document, EmailInboxConfig, NfeValidation, User
from app.ocr import IMAGE_MIME_TYPES, extract_text_with_ocr, is_image_ext
from app.plans import enforce_limit
from app.schemas import DocumentView
from app.storage import company_dir, save_upload, stage_uploads

router = APIRouter(prefix="/api/v1/documents", tags=["Documentos e planilhas"])
ALLOWED = {".pdf", ".xml", ".txt", ".md", ".csv", ".xlsx", ".xlsm", ".docx", ".json", *IMAGE_MIME_TYPES.keys()}
MAX_TEXT = 200_000


def table_analysis(rows: list[list]) -> dict:
    rows = [r for r in rows if any(str(c).strip() for c in r if c is not None)]
    if not rows:
        return {"type": "planilha", "rows": 0, "columns": [], "warnings": ["Arquivo sem dados."]}
    header, body = [str(c or "").strip() for c in rows[0]], rows[1:]
    empty = sum(1 for r in body for i in range(len(header)) if i >= len(r) or r[i] is None or str(r[i]).strip() == "")
    seen, dup = set(), 0
    for r in body:
        key = tuple(str(c) for c in r)
        dup += key in seen
        seen.add(key)
    warnings = []
    if empty:
        warnings.append(f"{empty} células vazias")
    if dup:
        warnings.append(f"{dup} linhas duplicadas")
    if len(set(header)) != len(header) or "" in header:
        warnings.append("Cabeçalho com colunas vazias ou repetidas")
    return {"type": "planilha", "rows": len(body), "columns": header[:100], "empty_cells": empty, "duplicate_rows": dup, "warnings": warnings}


def extract(ext: str, data: bytes) -> tuple[str, dict]:
    try:
        if ext in (".txt", ".md", ".json"):
            text = data.decode("utf-8", errors="replace")
            return text, {"type": "texto"}
        if ext == ".xml":
            text = data.decode("utf-8-sig", errors="replace")
            return text, {"type": "xml"}
        if ext == ".csv":
            text = data.decode("utf-8-sig", errors="replace")
            try:
                dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|")
            except csv.Error:
                dialect = csv.excel
            return text, table_analysis(list(csv.reader(io.StringIO(text), dialect)))
        if ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            rows = [list(r) for r in ws.iter_rows(values_only=True, max_row=50_000)]
            info = table_analysis(rows) | {"sheets": wb.sheetnames}
            text = "\n".join("\t".join("" if c is None else str(c) for c in r) for r in rows[:2000])
            return text, info
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:200])
            info = {"type": "pdf", "pages": len(reader.pages)}
            if not text.strip():
                ocr_text, engine = extract_text_with_ocr(".pdf", data)
                if ocr_text:
                    text = ocr_text
                    info["ocr"] = True
                    info["ocr_engine"] = engine
                else:
                    info["warnings"] = ["PDF sem texto extraível (OCR não conseguiu ler texto)."]
            return text, info
        if is_image_ext(ext):
            ocr_text, engine = extract_text_with_ocr(ext, data)
            info: dict = {"type": "imagem", "ocr": bool(ocr_text)}
            if engine:
                info["ocr_engine"] = engine
            if not ocr_text:
                info["warnings"] = ["Nenhum texto detectado via OCR (verifique se a IA está configurada ou a nitidez da imagem)."]
            return ocr_text, info
        if ext == ".docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", errors="replace")
            text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml)))
            return text, {"type": "documento"}
    except Exception as exc:  # noqa: BLE001 - arquivo corrompido não deve derrubar o upload
        return "", {"type": "desconhecido", "warnings": [f"Não foi possível ler o conteúdo: {exc.__class__.__name__}"]}
    return "", {}


def get_doc(db: Session, user: User, doc_id: int) -> Document:
    row = db.get(Document, doc_id)
    if not row or row.company_id != user.company_id:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return row


@router.get("", response_model=list[DocumentView])
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Document).where(Document.company_id == user.company_id).order_by(Document.id.desc())).all()


@router.get("/upload-config")
def upload_config(user: User = Depends(current_user)):
    return {"max_upload_mb": settings.max_upload_mb}


@router.post("", response_model=DocumentView, status_code=201)
async def upload_document(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    enforce_limit(db, user.company, "documents")
    stored, path, size, data = await save_upload(file, user.company_id, "documents", ALLOWED)
    try:
        enforce_limit(db, user.company, "storage_mb", size / 1024 / 1024)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    ext = path.suffix.lower()
    text, info = extract(ext, data)
    info["words"] = len(text.split())
    row = Document(company_id=user.company_id, original_name=(file.filename or stored)[:255], stored_name=stored,
                   content_type=(file.content_type or "")[:120], size_bytes=size, extracted_text=text[:MAX_TEXT],
                   analysis=info, uploaded_by=user.id)
    db.add(row)
    audit(db, user, "document.uploaded", row.original_name)
    db.commit()
    db.refresh(row)
    return row


@router.get("/{doc_id}/text")
def document_text(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_doc(db, user, doc_id)
    return {"id": row.id, "text": row.extracted_text[:20_000], "truncated": len(row.extracted_text) > 20_000}


@router.post("/{doc_id}/ocr", response_model=DocumentView)
def rerun_ocr(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_doc(db, user, doc_id)
    path = company_dir(row.company_id, "documents") / row.stored_name
    if not path.is_file():
        raise HTTPException(status_code=410, detail="Arquivo não está mais disponível no armazenamento.")
    ext = path.suffix.lower()
    if ext != ".pdf" and not is_image_ext(ext):
        raise HTTPException(status_code=400, detail="OCR está disponível apenas para imagens (PNG, JPG, WEBP, BMP, TIFF) e PDF.")
    ocr_text, engine = extract_text_with_ocr(ext, path.read_bytes())
    if not ocr_text:
        raise HTTPException(status_code=502, detail="Não foi possível extrair texto via OCR. Verifique se a IA multimodal está configurada.")
    info = dict(row.analysis or {})
    info["ocr"] = True
    if engine:
        info["ocr_engine"] = engine
    info["words"] = len(ocr_text.split())
    info.pop("warnings", None)
    row.extracted_text = ocr_text[:MAX_TEXT]
    row.analysis = info
    audit(db, user, "document.ocr", row.original_name)
    db.commit()
    db.refresh(row)
    return row


@router.get("/{doc_id}/download")
def download(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_doc(db, user, doc_id)
    path = company_dir(row.company_id, "documents") / row.stored_name
    if not path.is_file():
        raise HTTPException(status_code=410, detail="Arquivo não está mais disponível no armazenamento.")
    return FileResponse(path, filename=row.original_name, media_type="application/octet-stream")


def delete_documents(db: Session, company_id: int, doc_id: int | None = None) -> None:
    scope = Document.company_id == company_id
    workbook_in_use = (select(EmailInboxConfig.id)
                       .where(EmailInboxConfig.company_id == company_id,
                              EmailInboxConfig.workbook_document_id == Document.id)
                       .exists())
    if doc_id is None:
        validation_xml = (select(NfeValidation.id)
                          .where(NfeValidation.company_id == company_id, NfeValidation.document_id == Document.id)
                          .exists())
        scope = scope & ~workbook_in_use & ~(func.lower(Document.original_name).endswith(".xml") & validation_xml)
    else:
        scope = scope & (Document.id == doc_id)
        if db.scalar(select(Document.id).where(scope, workbook_in_use)):
            raise HTTPException(409, "Remova a planilha de controle da configuração da caixa de entrada antes de excluí-la.")
    ids = select(Document.id).where(scope)
    db.execute(update(NfeValidation).where(NfeValidation.company_id == company_id,
                                           NfeValidation.document_id.in_(ids)).values(document_id=None))
    names = db.scalars(delete(Document).where(scope).returning(Document.stored_name)).all()
    folder = company_dir(company_id, "documents")
    with stage_uploads(folder / name for name in names):
        db.commit()


@router.delete("/history", status_code=204)
def clear_history(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    audit(db, user, "document.history_cleared")
    delete_documents(db, user.company_id)


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = get_doc(db, user, doc_id)
    if row.uploaded_by != user.id and ROLE_LEVEL.get(user.role, 0) < ROLE_LEVEL["manager"]:
        raise HTTPException(status_code=403, detail="Somente gestores ou quem enviou podem excluir.")
    audit(db, user, "document.deleted", row.original_name)
    delete_documents(db, user.company_id, row.id)
