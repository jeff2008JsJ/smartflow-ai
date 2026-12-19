import logging
import re
import time
from urllib.parse import quote_plus
import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.deps import audit, current_user, require_role
from app.models import AIMessage, Document, Process, User
from app.plans import enforce_limit
from app.schemas import ChatMessageView, ChatRequest

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/assistant", tags=["Assistente de IA"])
STATUS_PT = {"todo": "a fazer", "in_progress": "em andamento", "blocked": "bloqueado", "done": "concluído"}
REQUEST_TIMEOUT = httpx.Timeout(120.0, connect=15.0)
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class ProviderError(Exception):
    pass


def _post_with_retry(url: str, *, headers: dict, payload: dict) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            r = httpx.post(url, timeout=REQUEST_TIMEOUT, headers=headers, json=payload)
            if getattr(r, "status_code", 200) in RETRYABLE_STATUSES and attempt == 0:
                logger.warning("AI provider transient HTTP %s on %s, retrying once", r.status_code, url)
                time.sleep(1.5)
                continue
            r.raise_for_status()
            return r
        except httpx.HTTPStatusError as exc:
            raise exc
        except httpx.HTTPError as exc:
            last_exc = exc
            logger.warning("AI provider network error (%s) on attempt %d: %s", type(exc).__name__, attempt + 1, exc)
            if attempt == 0:
                time.sleep(1.5)
                continue
            raise exc
    assert last_exc is not None
    raise last_exc


def _fetch_web_results(query: str, max_results: int = 5) -> list[tuple[str, str, str]]:
    """Lightweight web search (DuckDuckGo HTML) returning (title, url, snippet)."""
    try:
        r = httpx.get(
            f"https://html.duckduckgo.com/html/?q={quote_plus(query[:250])}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; SmartFlowAI/1.0)"},
            timeout=httpx.Timeout(12.0, connect=5.0),
            follow_redirects=True,
        )
        if r.status_code != 200:
            return []
        titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', r.text, re.S)
        snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
        urls = re.findall(r'class="result__url"[^>]*>(.*?)</a>', r.text, re.S)
        strip_tags = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s)).strip()
        items: list[tuple[str, str, str]] = []
        for i in range(min(max_results, len(titles))):
            t = strip_tags(titles[i])
            sn = strip_tags(snippets[i]) if i < len(snippets) else ""
            u = strip_tags(urls[i]) if i < len(urls) else ""
            if u and not u.startswith(("http://", "https://")):
                u = f"https://{u}"
            if t:
                items.append((t, u, sn))
        return items
    except Exception as exc:
        logger.warning("Web search fallback failed: %s", exc)
        return []


def _format_web_context(results: list[tuple[str, str, str]]) -> str:
    return "\n".join(f"- {t} ({u}): {sn}" for t, u, sn in results)


def _append_web_sources(text: str, sources: list[tuple[str, str]]) -> str:
    unique: list[str] = []
    seen: set[str] = set()
    for title, uri in sources:
        u = (uri or "").strip()
        t = (title or u).strip()
        if u and u not in seen:
            seen.add(u)
            unique.append(f"- {t}: {u}")
    if unique and "Fontes da web:" not in text:
        return f"{text.strip()}\n\nFontes da web:\n" + "\n".join(unique[:5])
    return text


_gemini_grounding_disabled_until: float = 0.0


def _call_single_provider(
    provider: str,
    key: str,
    base_url: str,
    model_name: str,
    system: str,
    messages: list[dict],
    *,
    web_search: bool = False,
    cached_web_results: list[tuple[str, str, str]] | None = None,
) -> str:
    global _gemini_grounding_disabled_until
    fallback_web_results: list[tuple[str, str, str]] = list(cached_web_results or [])

    def ensure_web_results() -> list[tuple[str, str, str]]:
        nonlocal fallback_web_results
        if not fallback_web_results and messages:
            fallback_web_results = _fetch_web_results(messages[-1].get("content", ""))
        return fallback_web_results

    if web_search and provider != "gemini":
        res = ensure_web_results()
        if res:
            system = f"{system}\n\nResultados recentes da web para a pergunta do usuário:\n{_format_web_context(res)}"
    try:
        if provider == "anthropic":
            model = model_name or settings.anthropic_model
            r = _post_with_retry(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                payload={"model": model, "max_tokens": 1500, "system": system, "messages": messages},
            )
            text = "".join(b.get("text", "") for b in r.json().get("content", []))
            if not text.strip():
                raise ProviderError("O provedor de IA não retornou texto na resposta. Tente reformular a pergunta.")
            return _append_web_sources(text, [(t, u) for t, u, _ in fallback_web_results]) if web_search else text
        if provider == "gemini":
            model = model_name or settings.gemini_model
            base = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            url = f"{base}/models/{model}:generateContent"
            headers = {"x-goog-api-key": key, "content-type": "application/json"}
            contents = [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages
            ]
            payload: dict = {"system_instruction": {"parts": [{"text": system}]}, "contents": contents}
            used_fallback = False
            if web_search:
                if time.monotonic() < _gemini_grounding_disabled_until:
                    used_fallback = True
                    res = ensure_web_results()
                    sys_with_web = (
                        f"{system}\n\nResultados recentes da web para a pergunta do usuário:\n{_format_web_context(res)}"
                        if res
                        else system
                    )
                    r = _post_with_retry(
                        url,
                        headers=headers,
                        payload={"system_instruction": {"parts": [{"text": sys_with_web}]}, "contents": contents},
                    )
                else:
                    payload["tools"] = [{"google_search": {}}]
                    r = httpx.post(url, timeout=REQUEST_TIMEOUT, headers=headers, json=payload)
                    if getattr(r, "status_code", 200) in {400, 403, 429}:
                        logger.warning("Gemini native google_search HTTP %s; falling back to web snippets", r.status_code)
                        if r.status_code in {403, 429}:
                            _gemini_grounding_disabled_until = time.monotonic() + 3600
                        used_fallback = True
                        res = ensure_web_results()
                        sys_with_web = (
                            f"{system}\n\nResultados recentes da web para a pergunta do usuário:\n{_format_web_context(res)}"
                            if res
                            else system
                        )
                        r = _post_with_retry(
                            url,
                            headers=headers,
                            payload={"system_instruction": {"parts": [{"text": sys_with_web}]}, "contents": contents},
                        )
                    else:
                        r.raise_for_status()
            else:
                r = _post_with_retry(url, headers=headers, payload=payload)
            data = r.json()
            candidates = data.get("candidates") or []
            if not candidates:
                logger.warning("Gemini returned no candidates: blockReason=%s", (data.get("promptFeedback") or {}).get("blockReason"))
                raise ProviderError("O provedor de IA não retornou texto na resposta. Tente reformular a pergunta.")
            parts = (candidates[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if not text.strip():
                logger.warning("Gemini returned empty text: finishReason=%s", candidates[0].get("finishReason"))
                raise ProviderError("O provedor de IA não retornou texto na resposta. Tente reformular a pergunta.")
            if web_search:
                if used_fallback:
                    text = _append_web_sources(text, [(t, u) for t, u, _ in fallback_web_results])
                else:
                    chunks = (candidates[0].get("groundingMetadata") or {}).get("groundingChunks") or []
                    sources = [
                        ((ch.get("web") or {}).get("title") or "", (ch.get("web") or {}).get("uri") or "")
                        for ch in chunks
                    ]
                    text = _append_web_sources(text, sources)
            return text
        if provider == "groq":
            base = (base_url or "https://api.groq.com/openai/v1").rstrip("/")
            model = model_name or settings.groq_model
            headers = {"Authorization": f"Bearer {key}"}
        elif provider == "ollama":
            base = (base_url or f"{settings.ollama_base_url.rstrip('/')}/v1").rstrip("/")
            model = model_name or settings.ollama_model
            headers = {"Authorization": f"Bearer {key}"} if key else {}
        else:
            base = (base_url or "https://api.openai.com/v1").rstrip("/")
            model = model_name or settings.openai_model
            headers = {"Authorization": f"Bearer {key}"} if key else {}
        r = _post_with_retry(
            f"{base}/chat/completions",
            headers=headers,
            payload={"model": model, "messages": [{"role": "system", "content": system}, *messages]},
        )
        choices = r.json().get("choices") or []
        text = (choices[0].get("message") or {}).get("content") if choices else ""
        if not (text or "").strip():
            raise ProviderError("O provedor de IA não retornou texto na resposta. Tente reformular a pergunta.")
        return _append_web_sources(text, [(t, u) for t, u, _ in fallback_web_results]) if web_search else text
    except ProviderError:
        raise
    except httpx.TimeoutException as exc:
        logger.warning("AI provider timeout (%s): %s", provider, exc)
        raise ProviderError("O provedor de IA demorou demais para responder. Tente novamente.")
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        logger.warning("AI provider HTTP %s (%s): %s", code, provider, exc.response.text[:300])
        if code == 429:
            raise ProviderError("Limite de requisições do provedor de IA atingido (erro 429). Aguarde alguns segundos e tente novamente.")
        if code == 503:
            raise ProviderError("O provedor de IA está temporariamente sobrecarregado (erro 503). Tente novamente em instantes.")
        raise ProviderError(f"O provedor de IA respondeu com erro {code}.")
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        logger.warning("AI provider error (%s): %s: %s", provider, type(exc).__name__, exc)
        raise ProviderError("Não foi possível contatar o provedor de IA.")


def call_model(system: str, messages: list[dict], *, web_search: bool = False) -> str:
    primary_provider = settings.model_provider.lower().strip()
    primary_configured = (
        bool(settings.model_base_url or settings.ollama_base_url)
        if primary_provider == "ollama"
        else bool(settings.model_api_key)
    )
    primary_err: ProviderError | None = None
    if primary_configured:
        try:
            return _call_single_provider(
                primary_provider,
                settings.model_api_key,
                settings.model_base_url,
                settings.model_name,
                system,
                messages,
                web_search=web_search,
            )
        except ProviderError as exc:
            primary_err = exc
            if not settings.fallback_configured:
                raise
            logger.warning(
                "Primary AI provider (%s) failed (%s); falling back to %s (%s)",
                primary_provider,
                exc,
                settings.fallback_model_provider,
                settings.fallback_model_name or "default",
            )
    if settings.fallback_configured:
        fb_provider = settings.fallback_model_provider.lower().strip()
        fb_key = settings.fallback_model_api_key or (
            settings.model_api_key if fb_provider == primary_provider else ""
        )
        return _call_single_provider(
            fb_provider,
            fb_key,
            settings.fallback_model_base_url,
            settings.fallback_model_name,
            system,
            messages,
            web_search=web_search,
        )
    if primary_err:
        raise primary_err
    raise ProviderError("Assistente de IA não configurado.")


def build_system(db: Session, user: User, document: Document | None, *, web_search: bool = False) -> str:
    procs = db.scalars(select(Process).where(Process.company_id == user.company_id, Process.status != "done")
                       .order_by(Process.due_date.is_(None), Process.due_date).limit(30)).all()
    lines = [f"- #{p.id} {p.title} ({STATUS_PT.get(p.status, p.status)}, prioridade {p.priority}"
             + (f", prazo {p.due_date:%d/%m/%Y}" if p.due_date else "") + ")" for p in procs]
    scope_rule = (
        "Você pode responder tanto sobre dados internos da empresa quanto perguntas externas/gerais usando a busca na web ativada. Para dados internos da empresa, nunca invente números."
        if web_search
        else "Você pode responder sobre dados internos da empresa e também perguntas gerais/externas; para dados internos da empresa, nunca invente números."
    )
    parts = [f"Você é o assistente do SmartFlow AI da empresa {user.company.name}. Responda em português do Brasil, de forma objetiva.",
             f"Usuário: {user.name} (perfil {user.role}). {scope_rule}",
             "Processos em aberto:\n" + ("\n".join(lines) or "(nenhum)")]
    if document:
        parts.append(f"Documento selecionado: {document.original_name}\nAnálise: {document.analysis}\nConteúdo (pode estar truncado):\n{document.extracted_text[:30000]}")
    return "\n\n".join(parts)


@router.get("/status")
def status(user: User = Depends(current_user)):
    return {
        "configured": settings.assistant_configured,
        "provider": settings.model_provider,
        "fallback_provider": settings.fallback_model_provider.lower().strip() if settings.fallback_configured else None,
        "web_search_supported": True,
    }


@router.get("/history", response_model=list[ChatMessageView])
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AIMessage).where(AIMessage.company_id == user.company_id, AIMessage.user_id == user.id)
                      .order_by(AIMessage.id.desc()).limit(50)).all()
    return list(reversed(rows))


def delete_messages(db: Session, *scope) -> None:
    db.execute(delete(AIMessage).where(*scope, AIMessage.role != "user"))
    db.execute(update(AIMessage).where(*scope, AIMessage.role == "user",
                                       or_(AIMessage.user_id.is_not(None), AIMessage.content != "", AIMessage.provider != ""))
               .values(user_id=None, content="", provider=""))


@router.delete("/history", status_code=204)
def clear_personal_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    delete_messages(db, AIMessage.company_id == user.company_id, AIMessage.user_id == user.id)
    db.commit()


@router.delete("/company-history", status_code=204)
def clear_history(user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    delete_messages(db, AIMessage.company_id == user.company_id)
    audit(db, user, "assistant.history_cleared")
    db.commit()


@router.delete("/history/{message_id}", status_code=204)
def delete_message(message_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(AIMessage).where(AIMessage.id == message_id, AIMessage.company_id == user.company_id,
                                           AIMessage.user_id == user.id))
    if not row:
        raise HTTPException(404, "Mensagem não encontrada.")
    delete_messages(db, AIMessage.id == row.id)
    db.commit()


@router.post("/chat", response_model=ChatMessageView)
def chat(payload: ChatRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not settings.assistant_configured:
        raise HTTPException(status_code=503, detail="Assistente não configurado. Defina MODEL_PROVIDER (groq, gemini, ollama, openai ou anthropic) e MODEL_API_KEY no .env do servidor.")
    enforce_limit(db, user.company, "ai_messages_month")
    document = None
    if payload.document_id:
        document = db.get(Document, payload.document_id)
        if not document or document.company_id != user.company_id:
            raise HTTPException(status_code=404, detail="Documento não encontrado.")
    past = db.scalars(select(AIMessage).where(AIMessage.company_id == user.company_id, AIMessage.user_id == user.id)
                      .order_by(AIMessage.id.desc()).limit(12)).all()
    messages = [{"role": m.role, "content": m.content} for m in reversed(past)] + [{"role": "user", "content": payload.message}]
    try:
        sys_prompt = build_system(db, user, document, web_search=payload.web_search)
        answer = call_model(sys_prompt, messages, web_search=True) if payload.web_search else call_model(sys_prompt, messages)
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    db.add(AIMessage(company_id=user.company_id, user_id=user.id, role="user", content=payload.message, provider=settings.model_provider))
    reply = AIMessage(company_id=user.company_id, user_id=user.id, role="assistant", content=answer, provider=settings.model_provider)
    db.add(reply)
    db.commit()
    db.refresh(reply)
    return reply
