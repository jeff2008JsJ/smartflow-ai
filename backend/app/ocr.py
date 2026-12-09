import base64
import io
import logging
from app.assistant import ProviderError, _post_with_retry
from app.config import settings

logger = logging.getLogger(__name__)

IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

OCR_PROMPT = (
    "Faça OCR fiel deste arquivo. Transcreva todo o texto visível, preservando títulos, "
    "tabelas, datas, CNPJs/CPFs, códigos e valores exatamente como aparecem. "
    "Retorne apenas o texto transcrito, sem comentários extras."
)


def is_image_ext(ext: str) -> bool:
    return ext.lower() in IMAGE_MIME_TYPES


def mime_for_ext(ext: str) -> str:
    ext = ext.lower()
    if ext == ".pdf":
        return "application/pdf"
    return IMAGE_MIME_TYPES.get(ext, "application/octet-stream")


def _ocr_with_ai(ext: str, data: bytes) -> tuple[str, str | None]:
    if not settings.assistant_configured:
        return "", None
    provider = settings.model_provider.lower().strip()
    key = settings.model_api_key
    mime = mime_for_ext(ext)
    b64 = base64.b64encode(data).decode("ascii")

    try:
        if provider == "gemini":
            model = settings.model_name or settings.gemini_model
            base = (settings.model_base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            r = _post_with_retry(
                f"{base}/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "content-type": "application/json"},
                payload={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"text": OCR_PROMPT},
                                {"inline_data": {"mime_type": mime, "data": b64}},
                            ],
                        }
                    ]
                },
            )
            candidates = r.json().get("candidates") or []
            if not candidates:
                return "", None
            parts = (candidates[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            return text, "gemini-ocr"

        if provider == "anthropic":
            model = settings.model_name or settings.anthropic_model
            block_type = "document" if ext == ".pdf" else "image"
            r = _post_with_retry(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                payload={
                    "model": model,
                    "max_tokens": 4096,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": block_type,
                                    "source": {"type": "base64", "media_type": mime, "data": b64},
                                },
                                {"type": "text", "text": OCR_PROMPT},
                            ],
                        }
                    ],
                },
            )
            text = "".join(b.get("text", "") for b in r.json().get("content", [])).strip()
            return text, "anthropic-ocr"

        if ext != ".pdf":
            if provider == "groq":
                base = (settings.model_base_url or "https://api.groq.com/openai/v1").rstrip("/")
                model = settings.model_name or settings.groq_model
                headers = {"Authorization": f"Bearer {key}"}
            elif provider == "ollama":
                base = (settings.model_base_url or f"{settings.ollama_base_url.rstrip('/')}/v1").rstrip("/")
                model = settings.model_name or settings.ollama_model
                headers = {"Authorization": f"Bearer {key}"} if key else {}
            else:
                base = (settings.model_base_url or "https://api.openai.com/v1").rstrip("/")
                model = settings.model_name or settings.openai_model
                headers = {"Authorization": f"Bearer {key}"} if key else {}

            r = _post_with_retry(
                f"{base}/chat/completions",
                headers=headers,
                payload={
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": OCR_PROMPT},
                                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                            ],
                        }
                    ],
                },
            )
            choices = r.json().get("choices") or []
            text = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
            return text, f"{provider}-ocr"
    except (ProviderError, Exception) as exc:  # noqa: BLE001
        logger.warning("AI OCR failed (%s): %s", provider, exc)
    return "", None


def _ocr_with_tesseract(ext: str, data: bytes) -> tuple[str, str | None]:
    if not is_image_ext(ext):
        return "", None
    try:
        from PIL import Image
        import pytesseract

        img = Image.open(io.BytesIO(data))
        try:
            text = pytesseract.image_to_string(img, lang="por+eng").strip()
        except Exception:  # noqa: BLE001
            text = pytesseract.image_to_string(img).strip()
        return text, "tesseract"
    except Exception as exc:  # noqa: BLE001
        logger.info("Local Tesseract OCR unavailable: %s", exc)
        return "", None


def extract_text_with_ocr(ext: str, data: bytes) -> tuple[str, str | None]:
    ext = ext.lower()
    text, engine = _ocr_with_ai(ext, data)
    if text:
        return text, engine
    text, engine = _ocr_with_tesseract(ext, data)
    if text:
        return text, engine
    return "", None
