import React from 'react'
import { FileText, ShieldCheck } from 'lucide-react'
import { Modal } from '../ui'

export type LegalDocKind = 'terms' | 'privacy'

/**
 * Dados do operador da plataforma — preencha antes de comercializar em produção.
 */
export const LEGAL_OPERATOR = {
  platformName: 'SmartFlow AI',
  legalName: '[PREENCHER: Razão Social da Empresa Operadora Ltda]',
  cnpj: '[PREENCHER: 00.000.000/0001-00]',
  address: '[PREENCHER: Rua/Av., nº, Bairro, Cidade/UF, CEP]',
  contactEmail: '[PREENCHER: contato@seudominio.com.br]',
  dpoEmail: '[PREENCHER: dpo@seudominio.com.br]',
  jurisdiction: '[PREENCHER: Comarca de Cidade/UF]',
  updatedAt: 'Dezembro de 2026',
}

function OperatorNotice() {
  return (
    <div
      style={{
        background: 'rgba(40, 124, 135, 0.09)',
        border: '1px solid rgba(40, 124, 135, 0.28)',
        borderRadius: 10,
        padding: '10px 12px',
        marginBottom: 14,
        fontSize: 12.5,
        lineHeight: 1.5,
      }}
    >
      <strong>Aviso ao operador (pré-produção):</strong> preencha os campos marcados com <code>[PREENCHER: ...]</code> em{' '}
      <code>frontend/src/components/LegalDocs.tsx</code> (Razão Social, CNPJ, endereço, e-mail de contato/DPO e foro) e valide o texto com sua assessoria jurídica antes de comercializar.
    </div>
  )
}

export default function LegalModal({
  kind,
  onClose,
  onSwitch,
}: {
  kind: LegalDocKind | null
  onClose: () => void
  onSwitch: (next: LegalDocKind) => void
}) {
  if (!kind) return null
  const isTerms = kind === 'terms'

  return (
    <Modal
      title={isTerms ? 'Termos de Uso' : 'Política de Privacidade (LGPD)'}
      onClose={onClose}
    >
      <div style={{ display: 'flex', gap: 8, marginBottom: 12, flexWrap: 'wrap' }}>
        <button
          type="button"
          className={isTerms ? 'primary-action' : 'secondary-action'}
          onClick={() => onSwitch('terms')}
        >
          <FileText size={14} /> Termos de Uso
        </button>
        <button
          type="button"
          className={!isTerms ? 'primary-action' : 'secondary-action'}
          onClick={() => onSwitch('privacy')}
        >
          <ShieldCheck size={14} /> Política de Privacidade (LGPD)
        </button>
      </div>

      <OperatorNotice />

      <div style={{ maxHeight: '56vh', overflowY: 'auto', paddingRight: 6, fontSize: 13.5, lineHeight: 1.6 }}>
        <p className="muted" style={{ marginTop: 0 }}>
          Última atualização: {LEGAL_OPERATOR.updatedAt} · Operador: <strong>{LEGAL_OPERATOR.legalName}</strong> (CNPJ {LEGAL_OPERATOR.cnpj})
        </p>

        {isTerms ? (
          <>
            <h4>1. Objeto e aceitação</h4>
            <p>
              Estes Termos de Uso regulam o acesso e a utilização da plataforma SaaS multiempresa <strong>{LEGAL_OPERATOR.platformName}</strong>,
              voltada à gestão de processos, automações, leitura de documentos/planilhas (incluindo OCR), validação configurável de NF-e,
              ingestão de e-mails e assistência com Inteligência Artificial. Ao criar conta ou acessar o sistema, o usuário e a empresa contratante
              concordam com estes Termos.
            </p>

            <h4>2. Cadastro, contas e isolamento multiempresa</h4>
            <p>
              Cada empresa possui ambiente isolado logicamente (<code>company_id</code>). O administrador da empresa é responsável por gerenciar
              convites, perfis de acesso e revogação de colaboradores, bem como manter a confidencialidade de senhas e tokens de webhook/IMAP.
            </p>

            <h4>3. Uso aceitável</h4>
            <p>
              É vedado utilizar a plataforma para fins ilícitos, envio de arquivos maliciosos, tentativa de acesso não autorizado a dados de outras
              empresas, engenharia reversa ou violação de direitos de terceiros e da legislação fiscal/trabalhista aplicável.
            </p>

            <h4>4. Recursos de IA, OCR e Validador NF-e</h4>
            <p>
              Os módulos de Assistente de IA, OCR e Validador de NF-e atuam como ferramentas de apoio operacional conforme as regras configuradas
              pela própria empresa contratante. A decisão final fiscal, contábil ou jurídica sobre emissão, liberação ou escrituração de notas
              fiscais permanece sob responsabilidade da empresa usuária.
            </p>

            <h4>5. Planos, cobrança e cancelamento</h4>
            <p>
              Os limites de usuários, processos, documentos, automações e armazenamento seguem o plano contratado (exibido em{' '}
              <strong>Configurações &gt; Plano</strong>). O cancelamento ou alteração de plano pode ser solicitado pelo administrador conforme as
              condições comerciais vigentes e o portal de cobrança integrado.
            </p>

            <h4>6. Propriedade intelectual</h4>
            <p>
              O software, marca, interface e código-fonte pertencem a <strong>{LEGAL_OPERATOR.legalName}</strong>. Os documentos, planilhas,
              processos e registros inseridos pela empresa contratante permanecem de propriedade exclusiva da própria empresa.
            </p>

            <h4>7. Disponibilidade, suporte e responsabilidade</h4>
            <p>
              Empregamos boas práticas de segurança, backups e monitoramento para manter a disponibilidade do serviço. Não respondemos por
              indisponibilidades causadas por terceiros (provedores de IA externos, servidores IMAP/Outlook, internet ou força maior) nem por
              configurações fiscais incorretas inseridas pela contratante.
            </p>

            <h4>8. Contato e foro</h4>
            <p>
              Dúvidas ou solicitações contratuais: <strong>{LEGAL_OPERATOR.contactEmail}</strong> · Endereço: {LEGAL_OPERATOR.address}.
              Fica eleito o foro de <strong>{LEGAL_OPERATOR.jurisdiction}</strong> para dirimir eventuais controvérsias, com renúncia a qualquer outro.
            </p>
          </>
        ) : (
          <>
            <h4>1. Compromisso com a LGPD (Lei nº 13.709/2018)</h4>
            <p>
              Esta Política descreve como <strong>{LEGAL_OPERATOR.legalName}</strong> (CNPJ {LEGAL_OPERATOR.cnpj}) trata dados pessoais no{' '}
              <strong>{LEGAL_OPERATOR.platformName}</strong>. No uso corporativo da plataforma, a empresa contratante atua em regra como{' '}
              <strong>Controladora</strong> dos documentos e dados de seus colaboradores/parceiros, e a operadora da plataforma atua como{' '}
              <strong>Operadora</strong> (e Controladora quanto aos dados cadastrais e de faturamento da conta).
            </p>

            <h4>2. Dados tratados</h4>
            <ul>
              <li><strong>Dados cadastrais e de acesso:</strong> nome, e-mail corporativo, perfil de acesso, empresa vinculada e hash seguro de senha (Argon2).</li>
              <li><strong>Dados operacionais inseridos pela empresa:</strong> processos, documentos (PDF, XML, imagens, planilhas), anexos de e-mail e histórico de chat com IA.</li>
              <li><strong>Logs técnicos e de auditoria:</strong> registros de ações administrativas, autenticação, endereço IP para proteção contra abuso e preferências de cookies.</li>
            </ul>

            <h4>3. Finalidades e bases legais (Art. 7º da LGPD)</h4>
            <p>
              Tratamos os dados exclusivamente para: (i) execução do contrato e prestação dos módulos da plataforma; (ii) segurança, prevenção a fraudes
              e trilha de auditoria (legítimo interesse e cumprimento de obrigação legal); (iii) comunicações transacionais (convites e recuperação de senha);
              e (iv) preferências opcionais/diagnósticos mediante consentimento no aviso de cookies.
            </p>

            <h4>4. Segurança e isolamento de dados</h4>
            <p>
              Aplicamos isolamento multiempresa por <code>company_id</code>, senhas com hash Argon2, revogação de sessões JWT, cabeçalhos de segurança
              HTTP (CSP, HSTS em produção), proteção contra SSRF em webhooks, validação de arquivos e criptografia em trânsito (HTTPS/TLS).
            </p>

            <h4>5. Compartilhamento com suboperadores</h4>
            <p>
              Os dados não são vendidos a terceiros. Quando ativados pela empresa ou pelo ambiente, podem trafegar por provedores estritamente
              necessários à operação: provedor de IA configurado (ex.: Google Gemini, Groq ou modelo local Ollama), serviço de e-mail (SMTP/IMAP) e
              gateway de pagamentos (Stripe), sempre nos limites da funcionalidade solicitada.
            </p>

            <h4>6. Retenção e exclusão</h4>
            <p>
              Documentos e registros permanecem disponíveis enquanto a conta estiver ativa ou pelo prazo necessário ao cumprimento de obrigações legais.
              Administradores podem excluir documentos e usuários diretamente na plataforma ou solicitar a eliminação completa da conta ao suporte.
            </p>

            <h4>7. Direitos dos titulares (Art. 18 da LGPD)</h4>
            <p>
              O titular pode solicitar confirmação da existência de tratamento, acesso, correção de dados incompletos ou desatualizados, anonimização,
              portabilidade, eliminação de dados tratados com consentimento e revogação do consentimento a qualquer momento.
            </p>

            <h4>8. Cookies e preferências</h4>
            <p>
              Utilizamos cookies essenciais para autenticação e segurança da sessão, além de categorias opcionais (preferências de interface e
              desempenho) gerenciáveis a qualquer momento em <strong>Preferências de cookies</strong> no rodapé.
            </p>

            <h4>9. Encarregado pelo Tratamento de Dados (DPO)</h4>
            <p>
              Para exercer direitos previstos na LGPD ou tirar dúvidas sobre privacidade, contate nosso canal de privacidade/DPO em{' '}
              <strong>{LEGAL_OPERATOR.dpoEmail}</strong> (ou suporte geral: <strong>{LEGAL_OPERATOR.contactEmail}</strong>) · {LEGAL_OPERATOR.address}.
            </p>
          </>
        )}
      </div>

      <div className="modal-actions" style={{ marginTop: 14 }}>
        <button type="button" className="primary-action" onClick={onClose}>Fechar</button>
      </div>
    </Modal>
  )
}
