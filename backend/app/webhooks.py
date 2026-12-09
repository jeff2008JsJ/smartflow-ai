import hashlib
import hmac
import ipaddress
import json
import socket
from urllib.parse import urlparse
import httpx
from app.config import settings


class WebhookError(Exception):
    pass


def check_destination(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise WebhookError("URL inválida.")
    if settings.allow_private_webhooks:
        return
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise WebhookError("Não foi possível resolver o endereço.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise WebhookError("Endereços internos/privados não são permitidos.")


def send_webhook(url: str, secret: str, payload: dict) -> tuple[int, str]:
    check_destination(url)
    body = json.dumps(payload, ensure_ascii=False, default=str).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "SmartFlow-AI-Webhook/1.0"}
    if secret:
        headers["X-SmartFlow-Signature"] = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    try:
        resp = httpx.post(url, content=body, headers=headers, timeout=10, follow_redirects=False)
    except httpx.HTTPError as exc:
        raise WebhookError(f"Falha de conexão: {exc.__class__.__name__}")
    return resp.status_code, resp.text[:500]
