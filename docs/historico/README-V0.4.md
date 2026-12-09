# SmartFlow AI — atualização 0.4 (identidade visual por empresa)

## O que foi incluído
- Nova tabela `company_branding`, criada automaticamente pelo SQLAlchemy na inicialização; não altera nem apaga as tabelas existentes.
- `GET /api/v1/company/branding`: consulta identidade visual da empresa autenticada.
- `PUT /api/v1/company/branding`: altera nome exibido, URL do logotipo e cores; restrito ao perfil `admin`.
- Tela Configurações > Identidade visual no painel React.
- Configurações são vinculadas ao `company_id` do token; uma empresa não consulta/edita a marca de outra.

## Instalação no Windows (projeto já instalado)
1. Faça backup da pasta do projeto e, se possível, do banco PostgreSQL antes de atualizar.
2. Extraia este ZIP. Copie as pastas `backend` e `frontend` para dentro da pasta atual do projeto (a pasta que contém `docker-compose.yml`) e aceite substituir os arquivos.
3. Preserve o arquivo `.env` existente. Não o substitua pelo `.env.example` e não compartilhe credenciais.
4. No PowerShell, na pasta que contém `docker-compose.yml`, execute:

   ```powershell
   docker compose up --build -d
   ```

5. Confira a API em `http://localhost:8000/docs` e abra o painel em `http://localhost:5173`.
6. Entre com o usuário administrador já cadastrado. Abra **Configurações** na barra lateral, altere a identidade visual e salve.

## Observações
- Não execute `docker compose down -v`: `-v` remove o volume do banco.
- A versão 0.4 aceita logotipo por URL pública ou caminho local iniciado por `/`; ainda não implementa upload de arquivo.
- Esta é uma versão de desenvolvimento. Antes de produção, configurar segredo JWT forte, HTTPS, política de backup, armazenamento de imagens, migrações formais e revisão de segurança.
