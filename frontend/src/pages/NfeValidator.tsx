import React, { useRef, useState } from 'react'
import { CheckCircle2, Copy, FileCheck2, Upload, XCircle } from 'lucide-react'
import { api, upload } from '../api'
import { Alert, Badge, Loading, PageHead, useAsync } from '../ui'

type Doc = { id: number; original_name: string; created_at: string }
type Check = { field: string; status: 'ok' | 'error' | 'warning'; found: string; expected: string; message: string }
type ItemRow = {
  code: string; description: string; nf_qty: number; expected_qty: number | null; diff_qty: number | null
  nf_unit_value: number | null; expected_unit_value: number | null; nf_total: number; expected_total: number | null
  ncm: string; cst: string; cfop: string; status: 'ok' | 'error'
}
type ValidationResult = {
  decision: 'LIBERAR' | 'CORRIGIR_STA'
  errors_count: number
  warnings_count: number
  summary: Record<string, any>
  checks: Check[]
  items_comparison: ItemRow[]
  sta_message: string
}

const fmtBrl = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }))
const isPdfOrImg = (name: string) => /\.(pdf|xml|png|jpe?g|webp|bmp|tiff?)$/i.test(name)
const isWorkbook = (name: string) => /\.(xlsx|xlsm)$/i.test(name)

export default function NfeValidator() {
  const docs = useAsync<Doc[]>(() => api('/api/v1/documents'))
  const modCfg = useAsync<any>(() => api('/api/v1/company/modules'))
  const [nfeDocId, setNfeDocId] = useState<number | ''>('')
  const [wbDocId, setWbDocId] = useState<number | ''>('')
  const [monthsText, setMonthsText] = useState('')
  const [recipientCnpj, setRecipientCnpj] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [uploading, setUploading] = useState<'' | 'nfe' | 'wb'>('')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [result, setResult] = useState<ValidationResult | null>(null)
  const nfeInput = useRef<HTMLInputElement>(null)
  const wbInput = useRef<HTMLInputElement>(null)

  const nfeConfig = modCfg.data?.nfe_config ?? {}
  const effectiveCnpj = recipientCnpj !== null ? recipientCnpj : (nfeConfig.recipient_cnpj ?? '')
  const partnerLabel = nfeConfig.partner_label || 'fornecedor'
  const validatorTitle = nfeConfig.validator_title || 'Validador de NF-e'
  const workbookLabel = nfeConfig.workbook_label || 'Planilha de controle'
  const customInstructions = nfeConfig.custom_instructions || ''
  const nfeDocs = (docs.data ?? []).filter(d => isPdfOrImg(d.original_name))
  const wbDocs = (docs.data ?? []).filter(d => isWorkbook(d.original_name))

  async function handleUpload(kind: 'nfe' | 'wb', files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    setUploading(kind); setError('')
    try {
      const created = await upload<Doc>('/api/v1/documents', file)
      await docs.reload()
      if (kind === 'nfe') setNfeDocId(created.id)
      else setWbDocId(created.id)
    } catch (err: any) { setError(err.message) }
    finally {
      setUploading('')
      if (kind === 'nfe' && nfeInput.current) nfeInput.current.value = ''
      if (kind === 'wb' && wbInput.current) wbInput.current.value = ''
    }
  }

  async function runValidation() {
    if (!nfeDocId) { setError('Selecione ou envie o PDF/imagem da NF-e.'); return }
    setBusy(true); setError(''); setResult(null); setCopied(false)
    try {
      const months = monthsText.split(/[,;\s]+/).map(s => s.trim()).filter(Boolean)
      const data = await api<ValidationResult>('/api/v1/nfe/validate', {
        method: 'POST',
        json: {
          nfe_document_id: Number(nfeDocId),
          workbook_document_id: wbDocId ? Number(wbDocId) : null,
          months: months.length ? months : null,
          expected_recipient_cnpj: effectiveCnpj.trim() || null,
        },
      })
      setResult(data)
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  async function copyStaMessage() {
    if (!result?.sta_message) return
    await navigator.clipboard.writeText(result.sta_message).catch(() => undefined)
    setCopied(true)
    setTimeout(() => setCopied(false), 2500)
  }

  return <section className="work-page wide">
    <PageHead
      title={validatorTitle}
      subtitle="Lê PDFs/imagens de NF-e (com OCR) e aplica as regras fiscais configuradas para a sua empresa em Configurações > Módulos."
    >
      <Badge tone="info">{nfeConfig.use_rptg_workbook ? 'Confronto com planilha ativo' : 'Validação fiscal da empresa'}</Badge>
    </PageHead>

    {customInstructions && (
      <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 14, padding: '12px 16px' }}>
        <strong style={{ fontSize: 13 }}>Orientações da empresa:</strong>{' '}
        <span className="muted" style={{ fontSize: 13 }}>{customInstructions}</span>
      </div>
    )}

    <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
      <div className="form-row">
        <div>
          <label className="field-label">PDF, XML ou imagem da NF-e</label>
          <div style={{ display: 'flex', gap: 8 }}>
            <select className="settings-input" style={{ flex: 1, marginBottom: 0 }} value={nfeDocId} onChange={e => setNfeDocId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Selecione um PDF, XML ou imagem enviado...</option>
              {nfeDocs.map(d => <option key={d.id} value={d.id}>{d.original_name}</option>)}
            </select>
            <button type="button" className="secondary-action" disabled={!!uploading} onClick={() => nfeInput.current?.click()}>
              <Upload size={15} /> {uploading === 'nfe' ? 'Lendo...' : 'Enviar NF'}
            </button>
            <input ref={nfeInput} type="file" hidden accept=".pdf,.xml,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff" onChange={e => handleUpload('nfe', e.target.files)} />
          </div>
        </div>

        <div>
          <label className="field-label">{workbookLabel} (.xlsm / .xlsx) — opcional</label>
          <div style={{ display: 'flex', gap: 8 }}>
            <select className="settings-input" style={{ flex: 1, marginBottom: 0 }} value={wbDocId} onChange={e => setWbDocId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Sem planilha (validar apenas regras da NF)</option>
              {wbDocs.map(d => <option key={d.id} value={d.id}>{d.original_name}</option>)}
            </select>
            <button type="button" className="secondary-action" disabled={!!uploading} onClick={() => wbInput.current?.click()}>
              <Upload size={15} /> {uploading === 'wb' ? 'Enviando...' : 'Enviar planilha'}
            </button>
            <input ref={wbInput} type="file" hidden accept=".xlsx,.xlsm" onChange={e => handleUpload('wb', e.target.files)} />
          </div>
        </div>
      </div>

      <div className="form-row" style={{ marginTop: 12 }}>
        <div>
          <label className="field-label">Meses do período (opcional — auto-detectado da NF)</label>
          <input className="settings-input" placeholder="Ex: 2026-10, 2026-11 (deixe vazio para detectar automático)" value={monthsText} onChange={e => setMonthsText(e.target.value)} />
        </div>
        <div>
          <label className="field-label">CNPJ do destinatário esperado (opcional — usa o configurado na empresa)</label>
          <input className="settings-input" placeholder="Vazio = valida qualquer CNPJ válido" value={effectiveCnpj} onChange={e => setRecipientCnpj(e.target.value)} />
        </div>
      </div>

      <div style={{ marginTop: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
        <button type="button" className="primary-action" disabled={busy || !nfeDocId} onClick={runValidation}>
          <FileCheck2 size={16} /> {busy ? 'Validando NF-e...' : 'Validar NF-e'}
        </button>
        {busy && <span className="muted">Extraindo dados fiscais e confrontando com a planilha...</span>}
      </div>
    </div>

    <Alert>{error || docs.error}</Alert>
    {docs.loading && !docs.data && <Loading />}

    {result && <>
      <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16, borderLeft: `5px solid ${result.decision === 'LIBERAR' ? '#2e9e6f' : '#d55b5b'}` }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            {result.decision === 'LIBERAR' ? <CheckCircle2 size={26} color="#2e9e6f" /> : <XCircle size={26} color="#d55b5b" />}
            <div>
              <strong style={{ fontSize: 18 }}>
                {result.decision === 'LIBERAR' ? 'LIBERAR NF — Todos os critérios validados' : `INFORMAR AO ${partnerLabel.toUpperCase()} PARA ARRUMAR (${result.errors_count} divergência(s))`}
              </strong>
              <div className="muted" style={{ fontSize: 13 }}>
                NF {result.summary.nf_number || '—'} · Emitente: {result.summary.sta_name || result.summary.emitter_name || '—'} ({result.summary.emitter_cnpj}) {result.summary.sta_code ? `· Cód. ${partnerLabel} ${result.summary.sta_code}` : ''} {result.summary.emitter_uf ? `· ${result.summary.emitter_uf}` : ''}
                {result.summary.months_checked?.length ? ` · Período: ${result.summary.months_checked.join(', ')}` : ''}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 13 }}>
            <span><strong>Produtos:</strong> {fmtBrl(result.summary.products_total)}</span>
            <span><strong>IPI:</strong> {fmtBrl(result.summary.ipi_total)}</span>
            <span><strong>ICMS:</strong> {fmtBrl(result.summary.icms_total)}</span>
            <span><strong>Total NF:</strong> {fmtBrl(result.summary.invoice_total)}</span>
          </div>
        </div>
      </div>

      <div className="table-card" style={{ marginBottom: 16 }}>
        <table>
          <thead><tr><th>Verificação</th><th>Status</th><th>Encontrado na NF</th><th>Esperado</th><th>Detalhe</th></tr></thead>
          <tbody>
            {result.checks.map((c, idx) => <tr key={idx}>
              <td><strong>{c.field}</strong></td>
              <td><Badge tone={c.status === 'ok' ? 'success' : c.status === 'warning' ? 'warning' : 'danger'}>{c.status === 'ok' ? 'OK' : c.status === 'warning' ? 'Aviso' : 'Erro'}</Badge></td>
              <td>{c.found}</td>
              <td className="muted">{c.expected}</td>
              <td>{c.message}</td>
            </tr>)}
          </tbody>
        </table>
      </div>

      {result.items_comparison.length > 0 && <div className="table-card" style={{ marginBottom: 16 }}>
        <table>
          <thead><tr><th>Código</th><th>Descrição</th><th>Qtd NF</th><th>Qtd Planilha</th><th>Vlr Unit.</th><th>Total NF</th><th>Total Planilha</th><th>NCM</th><th>CST</th><th>CFOP</th><th>Status</th></tr></thead>
          <tbody>
            {result.items_comparison.map((it, idx) => <tr key={idx}>
              <td><strong>{it.code}</strong></td>
              <td>{it.description}</td>
              <td>{it.nf_qty}</td>
              <td>{it.expected_qty ?? '—'}</td>
              <td>{fmtBrl(it.nf_unit_value)}</td>
              <td>{fmtBrl(it.nf_total)}</td>
              <td>{fmtBrl(it.expected_total)}</td>
              <td>{it.ncm || '—'}</td>
              <td>{it.cst || '—'}</td>
              <td>{it.cfop || '—'}</td>
              <td><Badge tone={it.status === 'ok' ? 'success' : 'danger'}>{it.status === 'ok' ? 'OK' : 'Divergente'}</Badge></td>
            </tr>)}
          </tbody>
        </table>
      </div>}

      <div className="settings-card" style={{ maxWidth: 'none' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <strong>{result.decision === 'LIBERAR' ? `Mensagem de liberação para o ${partnerLabel}` : `Mensagem de correção para enviar ao ${partnerLabel}`}</strong>
          <button type="button" className="secondary-action" onClick={copyStaMessage}><Copy size={14} /> {copied ? 'Copiado!' : 'Copiar mensagem'}</button>
        </div>
        <pre className="doc-preview" style={{ margin: 0 }}>{result.sta_message}</pre>
      </div>
    </>}
  </section>
}
