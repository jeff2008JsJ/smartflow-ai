# SmartFlow AI — versão inicial 0.1.0

Plataforma empresarial modular para automação de tarefas, integração de sistemas, análise de documentos, assistente de IA, relatórios e gestão de processos.

## Arquitetura inicial
- `frontend/`: React + TypeScript + Vite (painel inicial responsivo)
- `backend/`: Python + FastAPI (API inicial)
- `db`: PostgreSQL 16
- `docker-compose.yml`: ambiente local de desenvolvimento

## Executar no Windows
1. Instale Docker Desktop e inicie-o.
2. Abra o PowerShell na pasta `smartflow-ai`.
3. Execute: `docker compose up --build`
4. Painel: http://localhost:5173
5. API: http://localhost:8000
6. Documentação interativa da API: http://localhost:8000/docs

Para encerrar: `Ctrl+C` e depois `docker compose down`.

## Estado do projeto
Esta é a fundação executável, não uma plataforma pronta para produção. O painel contém dados ilustrativos/estados vazios e a API expõe endpoints iniciais. Autenticação, isolamento multiempresa, persistência dos módulos, integrações e chamadas aos modelos de IA ainda serão implementados e testados antes de qualquer uso com dados reais.

## Próximas entregas
1. Modelo de organizações, usuários, funções e permissões.
2. Autenticação e isolamento multi-tenant no banco.
3. CRUD de processos e automações, com histórico de execução.
4. Upload seguro e processamento de documentos.
5. Camada de provedores GPT/Claude e assistente com permissões.
6. Integrações, relatórios, auditoria, testes e implantação.

## Segurança
As credenciais de desenvolvimento do Compose são apenas locais. Troque-as antes de qualquer implantação. Não coloque chaves reais de IA no frontend ou no repositório; use variáveis de ambiente/gerenciador de segredos no backend.


## Autenticação inicial (versão 0.2)

Após iniciar a API, abra `http://localhost:8000/docs`. O cadastro inicial da primeira empresa fica disponível em `POST /api/v1/auth/register-company` somente enquanto não existir nenhuma empresa no banco. Esse primeiro usuário recebe o papel `admin`. Depois, use `POST /api/v1/auth/login` para obter um token e `GET /api/v1/auth/me` para validar a sessão (botão Authorize na documentação).

A senha é armazenada com hash Argon2. O token JWT expira em 60 minutos. A estrutura de empresas e usuários é uma base inicial; convites, recuperação de senha, controle granular de permissões, migrações formais e endurecimento de segurança ainda precisam ser implementados antes de produção. Troque `JWT_SECRET_KEY` no `.env` antes de qualquer uso fora do ambiente local.
