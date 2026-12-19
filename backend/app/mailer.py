from email.message import EmailMessage
import logging
import smtplib
from app.config import settings

log = logging.getLogger("smartflow.mailer")

ROLE_PT = {"admin": "Administrador", "manager": "Gestor", "member": "Colaborador"}


def send_email(to: str, subject: str, text_body: str, html_body: str | None = None, *, reply_to: str | None = None) -> bool:
    """Envia e-mail via SMTP. Retorna False sem falhar quando SMTP não está configurado ou indisponível."""
    if not settings.smtp_configured:
        return False
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    try:
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_user:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        return True
    except Exception:  # noqa: BLE001 - falha de SMTP não deve quebrar o fluxo principal
        log.exception("Falha ao enviar e-mail para %s", to)
        return False


def send_invite_email(to: str, company_name: str, role: str, invite_url: str) -> bool:
    role_label = ROLE_PT.get(role, role)
    subject = f"Convite para entrar em {company_name} no SmartFlow AI"
    text = (
        f"Olá,\n\nVocê recebeu um convite para acessar {company_name} no SmartFlow AI com o perfil {role_label}.\n"
        f"Acesse o link abaixo para criar sua conta (válido por 7 dias, uso único):\n\n{invite_url}\n"
    )
    html = (
        f"<p>Olá,</p><p>Você recebeu um convite para acessar <strong>{company_name}</strong> no SmartFlow AI "
        f"com o perfil <strong>{role_label}</strong>.</p>"
        f"<p><a href=\"{invite_url}\">Aceitar convite e criar conta</a></p>"
        f"<p style=\"color:#666;font-size:12px\">Link válido por 7 dias (uso único): {invite_url}</p>"
    )
    return send_email(to, subject, text, html)


def send_password_reset_email(to: str, user_name: str, reset_url: str) -> bool:
    subject = "Redefinição de senha — SmartFlow AI"
    text = (
        f"Olá, {user_name},\n\nRecebemos uma solicitação para redefinir sua senha no SmartFlow AI.\n"
        f"Use o link abaixo (válido por 1 hora, uso único):\n\n{reset_url}\n\n"
        "Se você não solicitou, ignore este e-mail.\n"
    )
    html = (
        f"<p>Olá, {user_name},</p><p>Recebemos uma solicitação para redefinir sua senha no SmartFlow AI.</p>"
        f"<p><a href=\"{reset_url}\">Redefinir minha senha</a></p>"
        f"<p style=\"color:#666;font-size:12px\">Link válido por 1 hora (uso único). Se não foi você, ignore este e-mail.</p>"
    )
    return send_email(to, subject, text, html)
