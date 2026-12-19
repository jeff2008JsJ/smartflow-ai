import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistant import ProviderError, call_model
from app.company_modules import get_company_config
from app.config import settings
from app.database import get_db
from app.deps import require_role
from app.models import AIMessage, AlertDeliveryLog, AutomationRun, EmailInboxConfig, EmailIngestLog, User
from app.nfe import _valid_cnpj
from app.plans import enforce_limit

router = APIRouter(prefix="/api/v1/diagnostics", tags=["Diagnóstico"])

TOPICS = {
    "smtp": r"smtp|e-?mail|convite|notific|alerta",
    "fiscal": r"nf-?e\b|danfe|nota fiscal|cnpj|fisc|ncm|cfop|validador",
    "ai": r"\bia\b|assistente|inteligencia artificial|gemini|groq|ollama|openai|anthropic|ocr",
    "uploads": r"upload|enviar arquivo|tamanho|anexo|pdf|planilha|limite",
    "errors": r"import|outlook|imap|falh|erro|automac|integrac",
    "services": r"indispon|servic|servidor|banco|agend|lentidao",
}

SYSTEM = (
    "Você é o assistente de diagnóstico do SmartFlow AI. Em português do Brasil simples, "
    "priorize os tópicos indicados, explique causas prováveis com base somente nas verificações "
    "e sugira até três próximos passos concretos, usando os caminhos informados. "
    "Diferencie configuração detectada de disponibilidade confirmada. "
    "Se não houver evidência da causa, diga isso. Não invente falhas, não solicite senhas ou chaves "
    "e não afirme que executou ou pode executar alterações."
)


class DiagnosticRequest(BaseModel):
    problem: str = Field(default="", max_length=1000)


class DiagnosticCheck(BaseModel):
    id: str
    label: str
    status: Literal["ok", "warning", "info"]
    detail: str
    next_step: str


def _checks(db: Session, company_id: int) -> list[DiagnosticCheck]:
    def check(key, label, status, detail, step):
        return DiagnosticCheck(id=key, label=label, status=status, detail=detail, next_step=step)

    config = get_company_config(db, company_id)
    rules = config["nfe_config"]
    smtp_ok = settings.smtp_configured and (not settings.smtp_user or bool(settings.smtp_password))
    smtp = check("smtp", "Envio de e-mail (SMTP)", "ok" if smtp_ok else "warning",
                 "Configuração de envio encontrada; a entrega não foi testada." if smtp_ok
                 else "A configuração de envio está incompleta; convites e alertas por e-mail podem não sair.",
                 "Use o teste de envio em Configurações → Alertas." if smtp_ok else
                 "Peça ao responsável pelo servidor para revisar SMTP_HOST, SMTP_FROM e, se houver autenticação, SMTP_USER e SMTP_PASSWORD.")

    enabled = config["enabled_modules"]["nfe_validator"]
    if not enabled:
        fiscal = check("fiscal", "Regras fiscais", "info", "O Validador de NF-e está desativado para esta empresa.",
                       "Se precisar validar notas, peça à administração da plataforma para ativar o módulo.")
    else:
        issues = []
        if not _valid_cnpj(rules["recipient_cnpj"]):
            issues.append("o CNPJ do destinatário não está configurado ou é inválido")
        if any(not re.fullmatch(r"[0-9]{8}", value) for value in rules["allowed_ncms"]):
            issues.append("há NCMs que não têm oito dígitos")
        if any(not re.fullmatch(r"[0-9]{2,4}", value) for value in rules["allowed_csts"]):
            issues.append("há códigos CST/CSOSN fora do formato esperado")
        fiscal = check("fiscal", "Regras fiscais", "warning" if issues else "ok",
                       ("Pontos a revisar: " + "; ".join(issues) + ".") if issues
                       else "O módulo está ativo e os formatos verificados estão corretos.",
                       "Em Configurações → Módulos, confira CNPJ, NCM, CST/CSOSN e alíquotas com o responsável fiscal.")

    ai = check("ai", "Provedor de IA", "ok" if settings.assistant_configured else "warning",
               "Há um provedor com credencial ou serviço local configurado; isso não comprova acesso."
               if settings.assistant_configured else "Não há provedor de IA pronto para uso; o diagnóstico básico continua disponível.",
               "Teste com uma pergunta no Assistente de IA. Se falhar, peça ao responsável pelo servidor para verificar o acesso e a cota."
               if settings.assistant_configured else
               "Peça ao responsável pelo servidor para configurar MODEL_PROVIDER e MODEL_API_KEY, ou o serviço local Ollama.")
    uploads = check("uploads", "Limite de upload", "info",
                    f"O limite da API é de {settings.max_upload_mb} MB por arquivo.",
                    "Se o arquivo passar do limite, reduza o tamanho. Se um arquivo menor também falhar, confira a cota do plano e o limite do servidor web.")

    since = datetime.now(timezone.utc) - timedelta(days=7)
    imports = db.scalar(select(func.count()).select_from(EmailIngestLog).where(
        EmailIngestLog.company_id == company_id, EmailIngestLog.created_at >= since,
        EmailIngestLog.status == "no_attachments"))
    alerts = db.scalar(select(func.count()).select_from(AlertDeliveryLog).where(
        AlertDeliveryLog.company_id == company_id, AlertDeliveryLog.created_at >= since, AlertDeliveryLog.status == "failed"))
    automations = db.scalar(select(func.count()).select_from(AutomationRun).where(
        AutomationRun.company_id == company_id, AutomationRun.started_at >= since, AutomationRun.status == "failed"))
    inbox_error = db.scalar(select(EmailInboxConfig.id).where(
        EmailInboxConfig.company_id == company_id, EmailInboxConfig.enabled.is_(True),
        EmailInboxConfig.last_error != "", EmailInboxConfig.last_polled_at >= since)) is not None
    errors = check("errors", "Erros recentes (7 dias)", "warning" if imports or alerts or automations or inbox_error else "ok",
                   f"Importações sem anexo aceito: {imports}. Alertas com falha: {alerts}. Automações com falha: {automations}."
                   + (" A última leitura da caixa de entrada registrou erro." if inbox_error else ""),
                   "Confira o histórico em Configurações → E-mail / Outlook e → Alertas, ou abra Automações para consultar as execuções.")
    services = check("services", "Serviços da plataforma", "info",
                     "A API respondeu e o banco pôde ser consultado. "
                     + ("O agendador está habilitado na configuração; a execução não foi testada." if settings.scheduler_enabled
                        else "O agendador está desativado na configuração; rotinas automáticas podem não rodar."),
                     "Se as rotinas não rodarem, peça ao responsável pelo servidor para verificar o agendador e os processos do serviço.")
    return [smtp, fiscal, ai, uploads, errors, services]


@router.post("")
def diagnose(payload: DiagnosticRequest, user: User = Depends(require_role("admin")), db: Session = Depends(get_db)):
    checks = _checks(db, user.company_id)
    normalized = "".join(c for c in unicodedata.normalize("NFKD", payload.problem.casefold()) if not unicodedata.combining(c))
    topics = [key for key, pattern in TOPICS.items() if re.search(pattern, normalized)]
    checks.sort(key=lambda item: (item.id not in topics, item.status != "warning"))
    answer = ""
    if settings.assistant_configured:
        enforce_limit(db, user.company, "ai_messages_month")
        # An anonymized user entry consumes quota without appearing in chat history.
        db.add(AIMessage(company_id=user.company_id, role="user", content=""))
        db.commit()
        facts = {"topicos": topics, "verificacoes": [item.model_dump() for item in checks]}
        try:
            answer = call_model(SYSTEM, [{"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]).strip()[:3500]
        except ProviderError:
            pass
    return {"mode": "ai" if answer else "basic", "answer": answer, "checks": checks}
