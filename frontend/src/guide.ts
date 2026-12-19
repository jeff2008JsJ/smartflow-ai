export type ModuleGuide = {
  page: string
  summary: string
  who: string
  steps: string[]
  tips: string[]
}

export const QUICK_START: { step: string; title: string; detail: string; page: string }[] = [
  {
    step: '1',
    title: 'Envie seus arquivos em Documentos',
    detail: 'Suba planilhas (.xlsx/.xlsm), PDFs ou fotos/imagens (PNG/JPG). PDFs digitalizados e imagens passam automaticamente por OCR.',
    page: 'Documentos',
  },
  {
    step: '2',
    title: 'Confira notas no Validador NF-e',
    detail: 'Selecione o PDF/imagem da NF-e e, se desejar, uma planilha de controle (.xlsm/.xlsx). O sistema valida IPI, ICMS, frete, volumes, pesos, NCM, CST, transportadora e itens.',
    page: 'Validador NF-e',
  },
  {
    step: '3',
    title: 'Pergunte ao Assistente de IA',
    detail: 'Escolha um documento de contexto ou clique no botão OCR no chat para enviar uma imagem/PDF e tirar dúvidas na hora.',
    page: 'Assistente de IA',
  },
  {
    step: '4',
    title: 'Organize rotinas e equipe',
    detail: 'Cadastre processos com prazo, crie automações agendadas, acompanhe relatórios e convide sua equipe em Configurações.',
    page: 'Processos',
  },
]

export const MODULE_GUIDES: Record<string, ModuleGuide> = {
  'Visão geral': {
    page: 'Visão geral',
    summary: 'Painel inicial com resumo da empresa, indicadores dos últimos 30 dias e atalhos para todos os módulos.',
    who: 'Todos os usuários',
    steps: [
      'Confira os 4 cartões de indicadores no topo: automações ativas, execuções nos últimos 30 dias, processos em aberto e horas economizadas.',
      'Clique em qualquer cartão em "Módulos da plataforma" para abrir a área desejada.',
      'Use a barra "Buscar módulos..." no canto superior direito para saltar rapidamente para qualquer tela.',
      'Sempre que tiver dúvida em qualquer página, clique no botão "Como funciona" no topo direito.',
    ],
    tips: [
      'Os números dos cartões são atualizados automaticamente conforme processos, automações e validações acontecem.',
    ],
  },
  'Documentos': {
    page: 'Documentos',
    summary: 'Repositório seguro da empresa para enviar PDFs, imagens (com OCR), planilhas (.xlsx/.xlsm/.csv) e textos.',
    who: 'Todos os usuários (exclusão por quem enviou ou Gestor/Admin)',
    steps: [
      'Arraste um ou mais arquivos para a área tracejada ou clique nela para escolher no computador. O limite por arquivo é exibido nessa área.',
      'Se o arquivo for imagem (PNG, JPG, WEBP, BMP, TIFF) ou PDF digitalizado sem texto selecionável, o OCR lê automaticamente o conteúdo.',
      'Para planilhas (.xlsx, .xlsm, .csv), o sistema já analisa quantidade de linhas, colunas, células vazias e linhas duplicadas.',
      'Use os botões de ação à direita de cada arquivo: Olho (ver texto extraído), OCR (reprocessar leitura OCR em imagens/PDFs), Robô (abrir no Assistente de IA), Download e Excluir.',
    ],
    tips: [
      'Arquivos enviados aqui ficam disponíveis tanto no Assistente de IA quanto no Validador NF-e.',
      'Se um PDF antigo apareceu sem texto antes da IA ser ativada, basta clicar no ícone de OCR para lê-lo novamente.',
    ],
  },
  'Validador NF-e': {
    page: 'Validador NF-e',
    summary: 'Módulo opcional por empresa que confere PDFs/imagens de NF-e usando as regras fiscais da própria empresa (com ou sem planilha de controle).',
    who: 'Empresas com o módulo ativado na Administração SaaS',
    steps: [
      'O administrador da empresa configura as próprias regras em Configurações > Módulos (CNPJ destinatário, NCMs, CSTs, IPI/ICMS, frete FOB, volumes/pesos ou modelo pré-configurado).',
      'No campo "PDF ou imagem da NF-e", escolha um arquivo já enviado ou clique em "Enviar NF" para subir na hora.',
      'Se a empresa usa planilha de controle (.xlsm/.xlsx), selecione-a; no modo genérico, basta deixar "Sem planilha" para validar somente as regras fiscais da NF.',
      'Clique em "Validar NF-e" e aguarde alguns segundos.',
      'Veja o veredito no topo (LIBERAR NF ou INFORMAR PARA ARRUMAR), a tabela de checagens fiscais/logísticas e, quando houver planilha, o confronto item a item.',
      'No resultado, envie as divergências para correção ou autorize a emissão na SEFAZ. Os modelos são configurados em Configurações > Módulos e os envios ficam no histórico da validação.',
    ],
    tips: [
      'Novas empresas começam com o módulo desativado e sem nenhuma regra fixa de terceiros; cada cliente usa apenas o que precisa.',
      'Se a NF estiver marcada como "PRÉ-VISUALIZAÇÃO - SEM VALOR FISCAL", aparece apenas um aviso amarelo informativo (não bloqueia a liberação prévia).',
    ],
  },
  'Coletas e Transportadoras': {
    page: 'Coletas e Transportadoras',
    summary: 'Acompanhe a confirmação, a retirada e o transporte de cada solicitação.',
    who: 'Empresas com o módulo ativado na Administração SaaS',
    steps: [
      'Cadastre a transportadora com seus dados de contato e registre a coleta, ou use "Criar coleta" em uma NF-e validada sem divergências.',
      'Registre a data prevista, o protocolo da transportadora e as mudanças de situação no acompanhamento.',
      'Filtre por "Sem confirmação", "Parada" ou "Atrasada" para priorizar cobranças. Abra o histórico para cobrar por e-mail, registrar um contato ou anexar um comprovante.',
      'Exporte o relatório de atrasos em Excel ou CSV.',
    ],
    tips: ['Ajuste as horas do prazo de acompanhamento (padrão: 24 h) e os canais de notificação em Configurações > Alertas.'],
  },
  'Assistente de IA': {
    page: 'Assistente de IA',
    summary: 'Chat de IA conectado aos processos em aberto, documentos e leitura OCR da sua empresa.',
    who: 'Todos os usuários',
    steps: [
      'Para perguntar sobre um arquivo já enviado, selecione-o no menu "Sem documento" à esquerda da caixa de mensagem.',
      'Para ler uma foto, print ou PDF na hora, clique no botão "OCR": o arquivo é enviado, lido via OCR e já selecionado como contexto.',
      'Digite sua pergunta (ou clique em uma sugestão pronta) e pressione Enter ou clique no botão Enviar.',
      'Use "Limpar conversa" no canto superior direito quando quiser iniciar um assunto novo sem o histórico anterior.',
    ],
    tips: [
      'Seja objetivo nas perguntas (ex.: "Liste os 5 maiores ofensores desta planilha" ou "Extraia CNPJ, data e valor total desta nota").',
      'A IA usa apenas dados da sua empresa e mantém o histórico isolado por usuário.',
    ],
  },
  'Processos': {
    page: 'Processos',
    summary: 'Controle de tarefas e rotinas operacionais com responsável, prioridade, prazo e status.',
    who: 'Todos os usuários',
    steps: [
      'Clique em "Novo processo" para cadastrar uma atividade com título, descrição, responsável, prioridade e data de prazo.',
      'Altere o status (A fazer, Em andamento, Bloqueado, Concluído) diretamente na lista conforme o trabalho avança.',
      'Itens com prazo vencido e ainda não concluídos aparecem destacados em vermelho.',
    ],
    tips: [
      'Os processos em aberto são lidos automaticamente pelo Assistente de IA — você pode perguntar "Quais processos estão atrasados?".',
    ],
  },
  'Automações': {
    page: 'Automações',
    summary: 'Fluxos manuais ou agendados que criam processos, disparam webhooks ou registram avisos automaticamente.',
    who: 'Gestores e Administradores (visualização para todos)',
    steps: [
      'Clique em "Nova automação" e defina nome, gatilho (manual ou recorrente em minutos/horas) e a ação desejada.',
      'Use o botão de executar manualmente para testar a automação na hora.',
      'Acompanhe o resultado de cada execução (sucesso ou falha) na tabela de histórico logo abaixo.',
    ],
    tips: [
      'Cada execução bem-sucedida contabiliza economia de tempo nos indicadores da Visão geral e Relatórios.',
    ],
  },
  'Integrações': {
    page: 'Integrações',
    summary: 'Conexão via webhooks HTTP com sistemas externos (ERP, CRM, Slack, n8n, Zapier, etc.).',
    who: 'Gestores e Administradores',
    steps: [
      'Cadastre o nome do sistema externo e a URL de destino do webhook.',
      'Opcionalmente, informe um segredo para que o SmartFlow assine cada envio com HMAC-SHA256.',
      'Use o botão de teste para confirmar que o sistema externo respondeu corretamente.',
    ],
    tips: [
      'Em produção, endereços internos/privados (localhost, 10.x, 192.168.x) são bloqueados por padrão por segurança.',
    ],
  },
  'Relatórios': {
    page: 'Relatórios',
    summary: 'Visão consolidada de execuções, falhas, processos, limites do plano e exportação em CSV.',
    who: 'Todos os usuários',
    steps: [
      'Analise o gráfico de execuções (sucesso x falha) e as barras de consumo do plano (usuários, processos, documentos, armazenamento e mensagens IA).',
      'Clique no botão de exportar CSV para baixar os dados e abrir no Excel.',
    ],
    tips: [
      'Se alguma barra de uso ficar vermelha, significa que o recurso está próximo do limite do plano atual.',
    ],
  },
  'Configurações': {
    page: 'Configurações',
    summary: 'Personalização da marca (nome, cores e logo), gestão de usuários/convites, segurança da conta e plano/cobrança.',
    who: 'Conta: todos · Marca, Usuários e Plano: Administradores',
    steps: [
      'Aba Identidade visual: altere o nome exibido, cores primária/secundária e envie o logo da empresa.',
      'Aba Usuários: convide novos membros informando e-mail e perfil (Colaborador, Gestor ou Administrador). Se o SMTP estiver ativo, o convite vai por e-mail; caso contrário, copie o link gerado.',
      'Aba Plano: acompanhe limites do plano e gerencie assinatura/faturas pelo Stripe quando configurado.',
      'Aba Minha conta: altere sua senha (ao trocar, sessões antigas são encerradas automaticamente por segurança).',
    ],
    tips: [
      'Perfis: Colaborador usa os módulos; Gestor também gerencia automações, integrações e exclusão de documentos; Administrador tem controle total.',
    ],
  },
  'Central de ajuda': {
    page: 'Central de ajuda',
    summary: 'Manual completo e pesquisável de todas as telas e fluxos do SmartFlow AI.',
    who: 'Todos os usuários',
    steps: [
      'Siga os 4 cartões de "Primeiros passos" se for seu primeiro acesso.',
      'Use o campo de busca para encontrar rapidamente qualquer funcionalidade (ex.: "OCR", "FOB", "NCM", "convite").',
      'Clique em "Abrir módulo" em qualquer cartão para ir direto à tela explicada.',
    ],
    tips: [
      'Em qualquer tela da plataforma, o botão "Como funciona" no topo direito abre o guia específico daquela tela.',
    ],
  },
}

export const ALL_GUIDES_ORDER = [
  'Visão geral',
  'Documentos',
  'Validador NF-e',
  'Coletas e Transportadoras',
  'Assistente de IA',
  'Processos',
  'Automações',
  'Integrações',
  'Relatórios',
  'Configurações',
]
