import React, { FormEvent, useState } from 'react'
import { ArrowRight, BookOpen, CheckCircle2, FileText, Lightbulb, Search, ShieldCheck } from 'lucide-react'
import { api, ApiError } from '../api'
import { ALL_GUIDES_ORDER, MODULE_GUIDES, QUICK_START } from '../guide'
import type { LegalDocKind } from '../components/LegalDocs'
import { Alert, Badge, Field, PageHead } from '../ui'

type Diagnostic = {
  mode: 'ai' | 'basic'
  answer: string
  checks: { id: string; label: string; status: 'ok' | 'warning' | 'info'; detail: string; next_step: string }[]
}

function DiagnosticsPanel() {
  const [problem, setProblem] = useState('')
  const [result, setResult] = useState<Diagnostic>()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  async function diagnose(event: FormEvent) {
    event.preventDefault()
    setError('')
    setLoading(true)
    setResult(undefined)
    try {
      setResult(await api<Diagnostic>('/api/v1/diagnostics', { method: 'POST', json: { problem: problem.trim() } }))
    } catch (error) {
      setError(error instanceof ApiError && error.status === 402 ? error.message
        : 'Não foi possível consultar o diagnóstico agora. Tente novamente em instantes.')
    } finally {
      setLoading(false)
    }
  }

  return <section className="settings-card" style={{ maxWidth: 'none', marginBottom: 18 }} aria-labelledby="diagnostics-title">
    <h3 id="diagnostics-title">Assistente de diagnóstico</h3>
    <p className="page-description">Confira a configuração e a saúde da sua empresa e receba sugestões de correção. Nenhuma configuração é alterada.</p>
    <form onSubmit={diagnose}>
      <Field label="Descreva o problema (opcional)">
        <textarea className="settings-input" rows={3} maxLength={1000} value={problem}
          placeholder="Ex.: O Outlook não importou os anexos de NF-e." onChange={event => setProblem(event.target.value)} />
      </Field>
      <p className="muted">Não informe senhas nem chaves. Ao usar a IA, enviamos apenas os tópicos identificados e o resumo das verificações.</p>
      <button type="submit" className="secondary-action" disabled={loading}>{loading ? 'Verificando…' : 'Executar diagnóstico'}</button>
    </form>
    {error && <Alert>{error}</Alert>}
    {result && <div aria-live="polite">
      <h4>{result.mode === 'ai' ? 'Orientação da IA' : 'Diagnóstico básico'}</h4>
      {result.answer && <p style={{ whiteSpace: 'pre-wrap' }}>{result.answer}</p>}
      <ul>
        {result.checks.map(item => <li key={item.id}>
          <strong>{item.label}</strong>{' '}
          <Badge tone={item.status === 'ok' ? 'success' : item.status}>{item.status === 'ok' ? 'Verificado' : item.status === 'warning' ? 'Atenção' : 'Informação'}</Badge>
          <p>{item.detail}<br />{item.next_step}</p>
        </li>)}
      </ul>
    </div>}
  </section>
}

export default function Help({
  back,
  open,
  onOpenLegal,
  onOpenCookies,
  isAdmin,
}: {
  back: () => void
  open?: (page: string) => void
  onOpenLegal?: (kind: LegalDocKind) => void
  onOpenCookies?: () => void
  isAdmin?: boolean
}) {
  const [q, setQ] = useState('')
  const term = q.trim().toLowerCase()

  const guides = ALL_GUIDES_ORDER.map(k => MODULE_GUIDES[k]).filter(g => {
    if (!g) return false
    if (!term) return true
    const haystack = [g.page, g.summary, g.who, ...g.steps, ...g.tips].join(' ').toLowerCase()
    return haystack.includes(term)
  })

  return <section className="work-page wide">
    <PageHead title="Central de ajuda — Como funciona" subtitle="Guia passo a passo de cada tela do SmartFlow AI para usar a plataforma sem se perder.">
      <button type="button" className="secondary-action" onClick={back}>Voltar à visão geral</button>
    </PageHead>

    {isAdmin && <DiagnosticsPanel />}

    <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 18 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
        <BookOpen size={18} />
        <strong style={{ fontSize: 15 }}>Primeiros passos (fluxo recomendado)</strong>
      </div>
      <div className="quickstart-grid">
        {QUICK_START.map(item => (
          <div className="quickstart-card" key={item.step}>
            <span className="quickstart-num">{item.step}</span>
            <h4>{item.title}</h4>
            <p>{item.detail}</p>
            {open && (
              <button type="button" className="footer-logout" onClick={() => open(item.page)}>
                Abrir {item.page} <ArrowRight size={13} style={{ verticalAlign: 'middle' }} />
              </button>
            )}
          </div>
        ))}
      </div>
    </div>

    <div className="guide-search">
      <Search size={16} />
      <input
        className="settings-input"
        style={{ marginBottom: 0, border: 'none', background: 'transparent', padding: '8px 4px', flex: 1 }}
        placeholder="Buscar no guia (ex.: NF-e, OCR, FOB, NCM, CST, convite, automação)..."
        value={q}
        onChange={e => setQ(e.target.value)}
        aria-label="Buscar no guia"
      />
    </div>

    <div className="guide-list">
      {guides.map(g => (
        <div className="settings-card guide-card" key={g.page} style={{ maxWidth: 'none' }}>
          <div className="guide-card-head">
            <div>
              <h3>{g.page}</h3>
              <p className="page-description" style={{ marginBottom: 6 }}>{g.summary}</p>
              <Badge tone="info">{g.who}</Badge>
            </div>
            {open && (
              <button type="button" className="secondary-action" onClick={() => open(g.page)}>
                Abrir módulo <ArrowRight size={14} />
              </button>
            )}
          </div>
          <ol className="guide-steps">
            {g.steps.map((s, i) => (
              <li key={i}><CheckCircle2 size={14} className="guide-step-icon" /><span>{s}</span></li>
            ))}
          </ol>
          {g.tips.length > 0 && (
            <div className="guide-tips">
              {g.tips.map((t, i) => (
                <div key={i} className="guide-tip"><Lightbulb size={14} /><span>{t}</span></div>
              ))}
            </div>
          )}
        </div>
      ))}
      {guides.length === 0 && <p className="page-description">Nenhum tópico encontrado para "{q}".</p>}
    </div>

    {(onOpenLegal || onOpenCookies) && (
      <div className="settings-card" style={{ maxWidth: 'none', marginTop: 18 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <strong style={{ fontSize: 15 }}>Documentos legais e privacidade (LGPD)</strong>
            <p className="page-description" style={{ margin: '4px 0 0' }}>
              Consulte as regras de uso da plataforma, o tratamento de dados pessoais (LGPD) e suas preferências de cookies.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {onOpenLegal && (
              <>
                <button type="button" className="secondary-action" onClick={() => onOpenLegal('terms')}>
                  <FileText size={14} /> Termos de Uso
                </button>
                <button type="button" className="secondary-action" onClick={() => onOpenLegal('privacy')}>
                  <ShieldCheck size={14} /> Política de Privacidade (LGPD)
                </button>
              </>
            )}
            {onOpenCookies && (
              <button type="button" className="secondary-action" onClick={onOpenCookies}>
                Preferências de cookies
              </button>
            )}
          </div>
        </div>
      </div>
    )}
  </section>
}
