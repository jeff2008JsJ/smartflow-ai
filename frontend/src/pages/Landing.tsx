import React, { ReactNode, useState } from 'react'
import { ArrowRight, Bot, Building2, CheckCircle2, FileCheck2, FileSpreadsheet, Mail, Play, ShieldCheck, Sparkles, Workflow } from 'lucide-react'
import { api, AuthResponse } from '../api'
import { LegalDocKind } from '../components/LegalDocs'

const FEATURES = [
  {
    icon: FileCheck2,
    title: 'Validador de NF-e (Individual e Lote)',
    desc: 'Envie múltiplos XMLs da SEFAZ, PDFs ou fotos de notas de uma só vez, receba parecer Liberar/Corrigir e exporte o relatório consolidado em Excel ou CSV.',
  },
  {
    icon: Bot,
    title: 'Assistente de IA com busca na web',
    desc: 'Responda dúvidas usando documentos internos da empresa ou ative a busca em tempo real na internet com fontes oficiais.',
  },
  {
    icon: FileSpreadsheet,
    title: 'Documentos, planilhas e OCR',
    desc: 'Leitura automática de PDFs escaneados, imagens/prints, XMLs e planilhas XLSX/XLSM para alimentar validações e consultas.',
  },
  {
    icon: Mail,
    title: 'E-mail / Outlook & Multiempresa',
    desc: 'Receba anexos direto do Outlook (webhook/Power Automate ou IMAP), com isolamento total por empresa, marca própria e regras configuráveis.',
  },
]

export default function Landing({
  onEnterLogin,
  onDemoLogin,
  onOpenCookies,
  onOpenLegal,
  themeSwitch,
}: {
  onEnterLogin: () => void
  onDemoLogin: (data: AuthResponse) => void
  onOpenCookies?: () => void
  onOpenLegal?: (kind: LegalDocKind) => void
  themeSwitch?: ReactNode
}) {
  const [demoLoading, setDemoLoading] = useState(false)
  const [demoError, setDemoError] = useState('')

  async function startDemo() {
    setDemoLoading(true)
    setDemoError('')
    try {
      const data = await api<AuthResponse>('/api/v1/auth/demo-login', { method: 'POST' })
      onDemoLogin(data)
    } catch (err: any) {
      setDemoError(err.message || 'Não foi possível iniciar a demonstração agora.')
    } finally {
      setDemoLoading(false)
    }
  }

  return (
    <div className="landing-page">
      <header className="landing-nav">
        <div className="landing-nav-inner">
          <div className="brand landing-brand">
            <div className="brand-mark"><Sparkles size={20} /></div>
            <div><strong>SmartFlow AI</strong><span>PLATAFORMA EMPRESARIAL</span></div>
          </div>
          <div className="landing-nav-actions">
            {themeSwitch}
            <button type="button" className="secondary-action" onClick={onEnterLogin}>
              Entrar
            </button>
            <button type="button" className="primary-action" disabled={demoLoading} onClick={startDemo}>
              <Play size={14} /> {demoLoading ? 'Abrindo demo...' : 'Testar demonstração'}
            </button>
          </div>
        </div>
      </header>

      <section className="landing-hero">
        <div className="landing-container">
          <div className="landing-eyebrow">
            <Sparkles size={14} /> PLATAFORMA SAAS MULTIEMPRESA COM IA E AUTOMAÇÃO
          </div>
          <h1>
            Automatize NF-e, documentos e processos com <em>Inteligência Artificial</em>
          </h1>
          <p className="landing-lead">
            Valide lotes de NF-e (XML, PDF e foto) com exportação em Excel/CSV, extraia dados com OCR,
            conecte sua caixa de e-mail Outlook e consulte um assistente de IA com busca na web — tudo
            isolado por empresa.
          </p>

          <div className="landing-cta-row">
            <button type="button" className="primary-action landing-cta-primary" disabled={demoLoading} onClick={startDemo}>
              <Play size={16} /> {demoLoading ? 'Preparando ambiente demo...' : 'Testar demonstração em 1 clique'}
            </button>
            <button type="button" className="secondary-action landing-cta-secondary" onClick={onEnterLogin}>
              Entrar na minha conta <ArrowRight size={15} />
            </button>
          </div>

          {demoError && <div className="error-message" role="alert" style={{ maxWidth: 560, margin: '14px auto 0' }}>{demoError}</div>}

          <p className="landing-demo-note">
            <CheckCircle2 size={14} /> Sem cadastro e sem cartão · Ambiente de demonstração isolado com dados 100% fictícios e XMLs prontos para testar.
          </p>

          <div className="landing-trust-strip">
            <span><Building2 size={15} /> Isolamento real por empresa</span>
            <span><ShieldCheck size={15} /> Adequado à LGPD</span>
            <span><Workflow size={15} /> Módulos e regras configuráveis</span>
          </div>
        </div>
      </section>

      <section className="landing-features">
        <div className="landing-container">
          <div className="landing-section-head">
            <h2>Tudo o que sua operação precisa em um só lugar</h2>
            <p>Comece testando agora mesmo em modo demonstração ou configure o ambiente dedicado da sua empresa.</p>
          </div>
          <div className="landing-feature-grid">
            {FEATURES.map(f => {
              const Icon = f.icon
              return (
                <article key={f.title} className="landing-feature-card">
                  <div className="landing-feature-icon"><Icon size={20} /></div>
                  <h3>{f.title}</h3>
                  <p>{f.desc}</p>
                </article>
              )
            })}
          </div>
        </div>
      </section>

      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <span>© {new Date().getFullYear()} <strong>SmartFlow AI</strong> · Plataforma configurável para empresas</span>
          <div className="landing-footer-links">
            {onOpenLegal && (
              <>
                <button type="button" className="footer-logout" onClick={() => onOpenLegal('terms')}>Termos de Uso</button>
                <button type="button" className="footer-logout" onClick={() => onOpenLegal('privacy')}>Política de Privacidade (LGPD)</button>
              </>
            )}
            {onOpenCookies && <button type="button" className="footer-logout" onClick={onOpenCookies}>Cookies (LGPD)</button>}
          </div>
        </div>
      </footer>
    </div>
  )
}
