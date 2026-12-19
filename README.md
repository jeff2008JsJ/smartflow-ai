# SmartFlow AI — versão 0.6.0 (MVP)

Plataforma empresarial multiempresa (SaaS) para processos, automações, documentos, assistente de IA, integrações, relatórios e identidade visual por empresa.

## O que está pronto

| Módulo | Funcionalidades |
|---|---|
| Autenticação | Primeiro acesso pela tela, login, logout com revogação de JWT, troca e recuperação de senha por e-mail (SMTP), convites com link de uso único e envio automático por e-mail, bloqueio após 5 tentativas erradas |
| Identidade visual | Nome, cores e logotipo (upload ou URL) por empresa, aplicados em toda a interface |
| Processos | Cadastro, edição, responsável, prazo, prioridade, status e filtros |
| Automações | Manuais ou agendadas (a cada N minutos), histórico de execuções, ações: criar processo, chamar webhook, registrar mensagem |
| Documentos | Upload de PDF, DOCX, XLSX, CSV, TXT, MD e JSON; extração de texto; validação de planilhas (células vazias, duplicadas, cabeçalho) |
| Assistente de IA | Groq, Google Gemini, Ollama (local), OpenAI, Anthropic ou qualquer API compatível com OpenAI (`MODEL_BASE_URL`), com contexto dos processos e do documento escolhido |
| Integrações | Webhooks com assinatura HMAC-SHA256 (`X-SmartFlow-Signature`) e botão de teste |
| Relatórios | Indicadores, execuções dos últimos 14 dias, uso do plano, exportação CSV |
| Equipe e permissões | Perfis Administrador, Gestor e Colaborador; auditoria das ações |
| Administração SaaS | Clientes, planos Free/Pro/Enterprise, limites por plano, suspensão de empresas e cobrança automática com Stripe (Checkout, Portal e Webhooks) |
| Segurança | Isolamento total entre empresas (`company_id` em todas as consultas), testes automáticos, cabeçalhos de segurança, bloqueio de webhooks para rede interna em produção |

## Executar localmente (Windows, macOS ou Linux)

1. Instale e abra o Docker Desktop.
2. Abra o terminal na pasta `smartflow-ai`.
3. Execute `docker compose up --build`.
4. Acesse http://localhost:5173.
5. No primeiro acesso, clique em **Configurar plataforma** e crie sua empresa e seu usuário. Esse usuário também administra o SaaS.
6. A documentação da API fica em http://localhost:8000/docs.

Para encerrar: `Ctrl+C` e depois `docker compose down`. **Não** use `docker compose down -v`, pois isso apaga o banco de dados.

Para alterar o limite por arquivo em Documentos (padrão: 20 MB), adicione `MAX_UPLOAD_MB=100` ao `.env` e execute `docker compose up -d api`. A cota de armazenamento do plano continua valendo.

Quem já usava a versão 0.5 não perde dados: ao iniciar, a API cria as tabelas novas e coloca as empresas existentes no plano Enterprise.

### Ativar o Assistente de IA

Crie (ou edite) o arquivo `.env` na pasta do projeto escolhendo um dos provedores (opções gratuitas: `groq`, `gemini` ou `ollama` local):

```
MODEL_PROVIDER=groq          # groq, gemini, ollama, openai ou anthropic
MODEL_API_KEY=sua-chave      # dispensado para ollama local
# Opcional: MODEL_BASE_URL (qualquer API compatível com OpenAI) e MODEL_NAME
```

Depois reinicie: `docker compose up -d api`. A chave fica somente no servidor.

Na **Central de ajuda → Assistente de diagnóstico**, administradores da empresa podem descrever um problema e verificar SMTP, regras fiscais, provedor de IA, upload, erros recentes e serviços. O provedor recebe apenas tópicos identificados e verificações resumidas, sem o texto livre, credenciais ou logs brutos. Os passos básicos continuam disponíveis sem IA. O diagnóstico não altera a configuração nem o código.

### E-mail transacional (SMTP), Alertas (E-mail/WhatsApp), Cobrança (Asaas e Stripe) e migrações Alembic

- **SMTP (convites, recuperação de senha e alertas por e-mail):** preencha `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` e `SMTP_USE_TLS` no `.env` / `.env.production`. Sem SMTP configurado, os convites continuam gerando o link para cópia manual.
- **Alertas automáticos (E-mail e WhatsApp):** configuráveis por empresa em **Configurações > Alertas** (destinatários de e-mail e canal de WhatsApp compatível com **WhatsApp Cloud API (Meta)**, **Evolution API** ou **Webhook genérico** com token opcional e proteção SSRF em produção). Notifica divergências de NF-e (validação individual, lote ou e-mail) e processos vencidos/próximos do vencimento sem duplicar alertas para o mesmo prazo.
- **Asaas (Pix, boleto e cartão recorrente em R$):** preencha `ASAAS_API_KEY`, `ASAAS_ENVIRONMENT` (`sandbox` ou `production`), `ASAAS_WEBHOOK_TOKEN`, `ASAAS_PRICE_PRO_BRL` e `ASAAS_PRICE_ENTERPRISE_BRL`, e configure o webhook no painel do Asaas para `https://seu-dominio/api/v1/billing/asaas/webhook` enviando o cabeçalho `asaas-access-token` igual a `ASAAS_WEBHOOK_TOKEN` (eventos: `PAYMENT_CONFIRMED`, `PAYMENT_RECEIVED`, `PAYMENT_OVERDUE`, `SUBSCRIPTION_DELETED`, `SUBSCRIPTION_INACTIVATED`, `PAYMENT_REFUNDED`).
- **Stripe (cobrança automática):** preencha `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PRO` e `STRIPE_PRICE_ENTERPRISE`, e aponte o webhook no painel do Stripe para `https://seu-dominio/api/v1/billing/webhook` (eventos: `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.payment_failed`).
- **Migrações Alembic:** dentro de `backend/`, execute `alembic upgrade head` (ou `docker compose exec api alembic upgrade head`).

### NF-e e coletas

- **DANFE fora do padrão:** se o PDF tiver texto e faltarem campos essenciais após a leitura normal, o Validador envia o texto ao provedor de IA configurado para tentar completar os campos ausentes. O resultado sinaliza a complementação; confira os valores no DANFE antes de usá-los. Sem um provedor disponível, o Validador mantém a leitura normal. A IA não confirma autorização na SEFAZ.

- **Respostas de NF-e:** em **Configurações > Módulos**, informe os destinatários e personalize os modelos. No resultado da validação, a ação correspondente envia as divergências para correção ou informa ao emissor que pode emitir na SEFAZ. O SmartFlow não emite a nota. Os envios ficam no histórico da validação; sem SMTP, é possível abrir a mensagem no aplicativo de e-mail (envio manual não confirmado pela plataforma).
- **Coletas e Transportadoras:** nas novas empresas, ative o módulo em **Administração SaaS**. Cadastre as transportadoras e acompanhe coletas ou crie um rascunho diretamente de uma NF-e sem divergências. Registre o protocolo, a evolução, contatos e comprovantes; exporte atrasos em Excel ou CSV.
- **Prazo de acompanhamento:** em **Configurações > Alertas**, ajuste o prazo em horas para destacar solicitações sem protocolo ou confirmação e coletas sem mudança de status após a confirmação (padrão: 24 h). Essas ocorrências e as retiradas fora da data prevista usam os canais de aviso já configurados.
- **Compartilhamento:** o histórico da coleta exibe um protocolo interno e dois links sem login, revogáveis separadamente. O emissor pode acompanhar o status, as datas e o histórico público; apenas quem tem o link privado da transportadora pode registrar protocolo, avançar o status e anexar comprovante. Configure `PUBLIC_APP_URL` para que as cobranças por e-mail incluam links válidos.

## Publicar em produção

Requisitos: um servidor Linux com Docker (VPS, por exemplo) e um domínio apontando para ele.

1. Copie o projeto para o servidor.
2. `cp .env.production.example .env.production` e preencha:
   - `PUBLIC_APP_URL` com o endereço final (ex.: `https://app.suaempresa.com.br`);
   - `APP_DOMAIN` com o domínio (ex.: `app.suaempresa.com.br`) e `ACME_EMAIL` para o certificado TLS automático do Caddy (ou deixe `APP_DOMAIN=:80` para testar sem domínio);
   - `POSTGRES_PASSWORD` com uma senha forte;
   - `JWT_SECRET_KEY` com o resultado de `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`;
   - `MAX_UPLOAD_MB`, se quiser alterar o limite por arquivo em Documentos (padrão: 20 MB);
   - `MODEL_PROVIDER` e `MODEL_API_KEY`, se for usar a IA.
3. Execute `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build`.
4. Acesse o domínio (HTTPS automático via Caddy) e faça o primeiro acesso.

O ambiente de produção usa **Caddy** (`Caddyfile`) com TLS automático (Let's Encrypt) e cabeçalhos de segurança na frente do Nginx/API, além do serviço `backup` que gera diariamente em `./backups/` cópias comprimidas do PostgreSQL (`db-*.dump`) e de `uploads` (`uploads-*.tar.gz`) com retenção configurável (`BACKUP_RETENTION_DAYS`, padrão 14 dias).

Para rodar um backup manual ou restaurar:

```
# Backup imediato
docker compose -f docker-compose.prod.yml --env-file .env.production exec backup /usr/local/bin/backup.sh

# Restauração (copie os arquivos para ./backups/ primeiro)
docker compose -f docker-compose.prod.yml --env-file .env.production exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U smartflow -d smartflow' < ./backups/db-AAAAMMDD-HHMMSS.dump
```

## Planos padrão

| Limite | Gratuito | Profissional (R$ 299/mês) | Enterprise |
|---|---|---|---|
| Usuários | 3 | 20 | Ilimitado |
| Automações | 5 | 50 | Ilimitado |
| Integrações | 2 | 20 | Ilimitado |
| Documentos | 50 | 2.000 | Ilimitado |
| Armazenamento | 100 MB | 5 GB | Ilimitado |
| Mensagens de IA/mês | 100 | 3.000 | Ilimitado |

Os valores ficam em `backend/app/plans.py`. Com o Stripe configurado, os administradores podem assinar ou gerenciar o plano em **Configurações > Plano**; o administrador da plataforma também pode ajustar manualmente em **Administração SaaS**.

## Testes

Backend (`pytest`):

```
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

Frontend (`Vitest` + Testing Library):

```
cd frontend
npm install
npm test
```

Os testes cobrem autenticação, recuperação de senha, branding, convites/SMTP, cobrança Stripe, migrações Alembic, todos os módulos, limites de plano, administração SaaS, isolamento entre empresas e fluxos críticos de interface.

## Estrutura

- `backend/app/` — API FastAPI (um arquivo por módulo)
- `backend/tests/` — testes automáticos
- `frontend/src/pages/` — telas de cada módulo
- `Caddyfile` — proxy reverso HTTPS automático (Let's Encrypt)
- `scripts/backup.sh` e `scripts/restore.sh` — backup e restauração de PostgreSQL e `uploads`
- `docker-compose.yml` — desenvolvimento; `docker-compose.prod.yml` — produção
- `docs/historico/` — notas das versões anteriores

## Próximos passos sugeridos

1. Conectores prontos para sistemas específicos (ERP, CRM, planilhas Google).
2. Testes E2E de interface (Playwright).
3. Redis para rate limit distribuído caso escale para múltiplos workers.
