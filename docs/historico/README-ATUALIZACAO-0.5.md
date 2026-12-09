# SmartFlow AI — atualização 0.5 (identidade visual persistente)

## O que esta atualização faz
- A tela Configurações carrega a identidade visual da empresa pela API autenticada.
- O botão Salvar identidade visual envia os dados para `PUT /api/v1/company/branding`.
- As configurações ficam associadas ao `company_id` do usuário autenticado no PostgreSQL.
- Ao abrir o painel novamente, a tela consulta `GET /api/v1/company/branding`.
- A API permite alteração somente para usuários com perfil `admin`.
- Não altera o login, o token JWT nem remove tabelas existentes.

## Instalação no Windows
1. Faça uma cópia de segurança da pasta atual do projeto.
2. Extraia este ZIP.
3. Copie as pastas `backend` e `frontend` para a pasta do projeto que contém `docker-compose.yml`, substituindo os arquivos quando solicitado.
4. Preserve seu `.env` atual. Este pacote não contém `.env` nem credenciais.
5. Não apague volumes e não execute `docker compose down -v`.
6. No PowerShell, na pasta que contém `docker-compose.yml`, execute:
   `docker compose up --build -d`
7. Atualize `http://localhost:5173` com `Ctrl+F5`, entre com seu administrador e abra Configurações.

## Teste
- Acesse Configurações.
- Altere o nome exibido e as cores.
- Clique em Salvar identidade visual.
- Deve aparecer a confirmação de gravação no banco.
- Atualize a página e confirme que os valores continuam salvos.

## Limitações conhecidas
- Logotipo aceita URL; upload de arquivo ainda não está implementado.
- Esta é uma atualização de desenvolvimento. Antes de produção, são necessárias migrações formais, HTTPS, segredo JWT forte, backups, rate limiting, política de armazenamento de arquivos e revisão de segurança.
- Os módulos de automação, documentos, IA, integrações, processos e relatórios continuam em planejamento; esta entrega não os declara funcionais.
