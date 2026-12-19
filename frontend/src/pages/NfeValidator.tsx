import React, { useRef, useState } from 'react'
import { CheckCircle2, Copy, Download, FileCheck2, FileSpreadsheet, Layers, Trash2, Upload, XCircle } from 'lucide-react'
import { api, downloadPost, fmtDateTime, upload } from '../api'
import { Alert, Badge, CleanupActions, Field, Loading, PageHead, useAsync } from '../ui'

type Doc = { id: number; original_name: string; created_at: string }
type Check = { field: string; status: 'ok' | 'error' | 'warning'; found: string; expected: string; message: string }
type ItemRow = {
  code: string; description: string; nf_qty: number; expected_qty: number | null; diff_qty: number | null
  nf_unit_value: number | null; expected_unit_value: number | null; nf_total: number; expected_total: number | null
  ncm: string; cst: string; cfop: string; status: 'ok' | 'error'
}
type ValidationResult = {
  validation_id?: number
  reply_status?: ReplyStatus
  replies?: Reply[]
  decision: 'LIBERAR' | 'CORRIGIR_STA'
  errors_count: number
  warnings_count: number
  summary: Record<string, any> & { ai_extracted_fields?: string[]; sefaz_protocol?: { number: string; received_at: string; environment?: 'production' | 'homologation'; source?: 'danfe' } | null }
  checks: Check[]
  items_comparison: ItemRow[]
  sta_message: string
}
type ReplyStatus = 'pending' | 'correction_sent' | 'released'
type Reply = { id: number; action: 'correction' | 'approval'; recipients: string[]; subject: string; delivery: string; created_at: string }
type ReplyPreview = { subject: string; text_body: string; html_body: string; mailto?: string | null }
type Recent = { id: number; filename: string; created_at: string; status: ReplyStatus }
const replyStatus: Record<ReplyStatus, string> = { pending: 'Pendente', correction_sent: 'Divergências enviadas', released: 'Liberada' }
const replyDelivery: Record<string, string> = { sent: 'Enviado via SMTP', manual: 'Preparado para envio manual', failed: 'Falha no envio', partial: 'Envio parcial' }
type BatchItem = {
  document_id: number
  document_name: string
  decision: 'LIBERAR' | 'CORRIGIR_STA' | 'ERRO'
  status_label: string
  nf_number: string
  series: string
  issue_date: string
  emitter_name: string
  emitter_cnpj: string
  emitter_uf: string
  products_total: number | null
  ipi_total: number | null
  icms_total: number | null
  invoice_total: number | null
  errors_count: number
  warnings_count: number
  divergences: string[]
  error_detail: string
  result: ValidationResult | null
}
type BatchResult = {
  summary: {
    total: number
    approved: number
    needs_correction: number
    failed: number
    total_invoice_value: number
  }
  items: BatchItem[]
}

const fmtBrl = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }))
const isPdfOrImg = (name: string) => /\.(pdf|xml|png|jpe?g|webp|bmp|tiff?)$/i.test(name)
const isWorkbook = (name: string) => /\.(xlsx|xlsm)$/i.test(name)
const hasProductionProtocol = (protocol: ValidationResult['summary']['sefaz_protocol']) =>
  Boolean(protocol && protocol.environment !== 'homologation')

function EmailPreview({ title, preview }: { title: string; preview: ReplyPreview }) {
  const [copyNotice, setCopyNotice] = useState('')
  const [error, setError] = useState('')
  async function copyPreview() {
    setError(''); setCopyNotice('')
    if (typeof ClipboardItem !== 'undefined' && navigator.clipboard?.write) {
      try {
        await navigator.clipboard.write([new ClipboardItem({
          'text/html': new Blob([preview.html_body], { type: 'text/html' }),
          'text/plain': new Blob([preview.text_body], { type: 'text/plain' }),
        })])
        setCopyNotice('E-mail formatado copiado.')
        return
      } catch {
        // Alguns navegadores só permitem copiar texto.
      }
    }
    try {
      await navigator.clipboard.writeText(preview.text_body)
      setCopyNotice('E-mail copiado em texto simples.')
    } catch {
      setError('Não foi possível copiar. Selecione e copie o conteúdo na prévia.')
    }
  }
  return <section aria-label={title}>
    <p><strong>Assunto:</strong> {preview.subject}</p>
    <iframe title={title} sandbox="" srcDoc={preview.html_body} style={{ width: '100%', height: 360, border: '1px solid #cbd5e1', background: '#fff' }} />
    <button className="secondary-action" type="button" onClick={copyPreview}><Copy size={14} /> Copiar formatado (Outlook)</button>
    <Alert>{error}</Alert><Alert kind="success">{copyNotice}</Alert>
  </section>
}

function PickupEmail({ validationId }: { validationId: number }) {
  const url = `/api/v1/pickups/from-nfe/${validationId}`
  const options = useAsync<{ carriers: { id: number; name: string; email: string }[]; default_carrier_id: number | null }>(
    () => api(`${url}/email-carriers`), [url])
  const [selection, setSelection] = useState<string | null>(null)
  const [preview, setPreview] = useState<ReplyPreview | null>(null)
  const [sent, setSent] = useState<{ delivery: string; mailto: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const carrierId = selection ?? String(options.data?.default_carrier_id ?? '')
  const carrier = options.data?.carriers.find(row => String(row.id) === carrierId)
  const emailUrl = `${url}/email/${carrierId}`
  const mailto = sent ? sent.mailto : preview?.mailto

  async function run(send: boolean) {
    setBusy(true); setError('')
    try {
      if (send) setSent(await api(emailUrl, { method: 'POST' }))
      else setPreview(await api(`${emailUrl}/preview`))
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  return <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
    <h3>E-mail de solicitação de coleta</h3>
    {options.loading && <Loading />}
    {options.data && (options.data.carriers.length ? <>
      <Field label="Transportadora para coleta"><select className="settings-input" value={carrierId} disabled={busy}
        onChange={event => { setSelection(event.target.value); setPreview(null); setSent(null); setError('') }}>
        <option value="">Selecione...</option>
        {options.data.carriers.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></Field>
      {carrier && <p className="muted">{carrier.email ? `Para: ${carrier.email}` : 'Cadastre o e-mail da transportadora para enviar pela plataforma.'}</p>}
      {!preview && <button type="button" className="secondary-action" disabled={busy || !carrier} onClick={() => run(false)}>Prévia do e-mail de coleta</button>}
      {preview && <>
        <EmailPreview key={carrierId} title="Prévia do e-mail de coleta" preview={preview} />
        <div className="row-actions" style={{ flexWrap: 'wrap' }}>
          <button type="button" className="primary-action" disabled={busy || !carrier?.email || Boolean(sent)} onClick={() => run(true)}>Enviar e-mail de coleta</button>
          {mailto && <a className="secondary-action" href={mailto}>Abrir e-mail de coleta no aplicativo</a>}
        </div>
        <p className="muted">Revise os dados antes de enviar. Se precisar anexar o DANFE ou o XML, use seu aplicativo de e-mail.</p>
      </>}
      {sent && <p role="status">{replyDelivery[sent.delivery]}</p>}
    </> : <p className="muted">Cadastre uma transportadora no módulo Coletas e Transportadoras.</p>)}
    <Alert>{error || options.error}</Alert>
  </div>
}

function ValidationActions({ result, onReply, onPickupCreated }: { result: ValidationResult; onReply: () => void; onPickupCreated?: (id: number) => void }) {
  const [status, setStatus] = useState(result.reply_status ?? 'pending')
  const [replies, setReplies] = useState(result.replies ?? [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [mailto, setMailto] = useState('')
  const [preview, setPreview] = useState<ReplyPreview | null>(null)
  const approved = result.decision === 'LIBERAR'
  const alreadyIssued = approved && hasProductionProtocol(result.summary.sefaz_protocol)
  const replyUrl = `/api/v1/nfe/validations/${result.validation_id}/reply/${approved ? 'approval' : 'correction'}`
  async function send() {
    setBusy(true); setError(''); setMailto('')
    try {
      const data = await api<{ reply: Reply; reply_status: ReplyStatus; mailto: string | null }>(
        replyUrl, { method: 'POST' })
      setReplies(previous => [data.reply, ...previous])
      setStatus(data.reply_status)
      setMailto(data.mailto ?? '')
      onReply()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  async function togglePreview() {
    setError('')
    if (preview) {
      setPreview(null)
      return
    }
    setBusy(true)
    try {
      setPreview(await api<ReplyPreview>(`${replyUrl}/preview`))
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  async function createPickup() {
    setBusy(true); setError('')
    try {
      const pickup = await api<{ id: number }>(`/api/v1/pickups/from-nfe/${result.validation_id}`, { method: 'POST' })
      onPickupCreated?.(pickup.id)
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  const emailLink = mailto || (status === 'pending' ? preview?.mailto : null)
  return <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
    <div className="module-title"><h3>Resposta ao emissor</h3><Badge tone={status === 'pending' && !alreadyIssued ? 'warning' : 'success'}>{alreadyIssued ? 'Já emitida' : replyStatus[status]}</Badge></div>
    <div className="row-actions" style={{ flexWrap: 'wrap' }}>
      {!alreadyIssued && <button className="primary-action" type="button" disabled={busy || status !== 'pending'} onClick={send}>
        {approved ? 'Autorizar emissão na SEFAZ' : 'Enviar divergências para correção'}
      </button>}
      {!alreadyIssued && <button className="secondary-action" type="button" disabled={busy} aria-expanded={Boolean(preview)} onClick={togglePreview}>
        {preview ? 'Fechar prévia do e-mail' : 'Prévia do e-mail'}
      </button>}
      {approved && onPickupCreated && <button className="secondary-action" type="button" disabled={busy} onClick={createPickup}>Criar coleta</button>}
      {emailLink && <a className="secondary-action" href={emailLink}>Abrir no aplicativo de e-mail</a>}
    </div>
    <Alert>{error}</Alert>
    {preview && <EmailPreview title={approved ? 'Prévia do e-mail de autorização de emissão' : 'Prévia do e-mail de divergências'} preview={preview} />}
    <h4 className="sub-title">Histórico de envios</h4>
    {replies.length ? <ul>{replies.map(reply => <li key={reply.id}>
      <strong>{replyDelivery[reply.delivery]}</strong> · {fmtDateTime(reply.created_at)} · {reply.subject} — {reply.recipients.join(', ')}
    </li>)}</ul> : <p className="muted">Nenhum envio registrado para esta validação.</p>}
    {emailLink && <p className="muted">A plataforma não confirma envios feitos no aplicativo de e-mail.</p>}
  </div>
}

export default function NfeValidator({ onPickupCreated, isAdmin }: { onPickupCreated?: (id: number) => void; isAdmin?: boolean }) {
  const docs = useAsync<Doc[]>(() => api('/api/v1/documents'))
  const modCfg = useAsync<any>(() => api('/api/v1/company/modules'))
  const recent = useAsync<Recent[]>(() => api('/api/v1/nfe/validations'))
  const [historyVersion, setHistoryVersion] = useState(0)
  const [mode, setMode] = useState<'single' | 'batch'>('single')
  const [nfeDocId, setNfeDocId] = useState<number | ''>('')
  const [selectedBatchIds, setSelectedBatchIds] = useState<number[]>([])
  const [wbDocId, setWbDocId] = useState<number | ''>('')
  const [monthsText, setMonthsText] = useState('')
  const [recipientCnpj, setRecipientCnpj] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [exporting, setExporting] = useState<'' | 'xlsx' | 'csv'>('')
  const [uploading, setUploading] = useState<'' | 'nfe' | 'batch' | 'wb'>('')
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const [result, setResult] = useState<ValidationResult | null>(null)
  const [batchResult, setBatchResult] = useState<BatchResult | null>(null)
  const [expandedBatchId, setExpandedBatchId] = useState<number | null>(null)
  const nfeInput = useRef<HTMLInputElement>(null)
  const batchInput = useRef<HTMLInputElement>(null)
  const wbInput = useRef<HTMLInputElement>(null)

  const nfeConfig = modCfg.data?.nfe_config ?? {}
  const effectiveCnpj = recipientCnpj !== null ? recipientCnpj : (nfeConfig.recipient_cnpj ?? '')
  const partnerLabel = nfeConfig.partner_label || 'fornecedor'
  const validatorTitle = nfeConfig.validator_title || 'Validador de NF-e'
  const workbookLabel = nfeConfig.workbook_label || 'Planilha de controle'
  const customInstructions = nfeConfig.custom_instructions || ''
  const nfeDocs = (docs.data ?? []).filter(d => isPdfOrImg(d.original_name))
  const wbDocs = (docs.data ?? []).filter(d => isWorkbook(d.original_name))
  const working = busy || Boolean(exporting || uploading)

  function clearScreen() {
    setMode('single'); setNfeDocId(''); setSelectedBatchIds([]); setWbDocId('')
    setMonthsText(''); setRecipientCnpj(null); setResult(null); setBatchResult(null)
    setExpandedBatchId(null); setCopied(false); setError('')
    for (const input of [nfeInput, batchInput, wbInput]) {
      if (input.current) input.current.value = ''
    }
  }

  async function removeValidation(id?: number) {
    if (!confirm(id === undefined
      ? 'Excluir todas as validações e o histórico de respostas da empresa? Os documentos enviados serão mantidos. Esta ação não pode ser desfeita.'
      : 'Excluir esta validação e seu histórico de respostas? O documento enviado será mantido.')) return
    setBusy(true); setError('')
    try {
      await api(`/api/v1/nfe/validations/${id ?? 'history'}`, { method: 'DELETE' })
      if (id === undefined) clearScreen()
      else {
        if (result?.validation_id === id) { setResult(null); setCopied(false) }
        if (batchResult) {
          const item = batchResult.items.find(item => item.result?.validation_id === id)
          if (item) {
            const items = batchResult.items.filter(row => row !== item)
            setBatchResult(items.length ? { ...batchResult, items, summary: {
              total: items.length,
              approved: items.filter(row => row.decision === 'LIBERAR').length,
              needs_correction: items.filter(row => row.decision === 'CORRIGIR_STA').length,
              failed: items.filter(row => row.decision === 'ERRO').length,
              total_invoice_value: items.reduce((total, row) => total + (row.invoice_total ?? 0), 0),
            } } : null)
            if (expandedBatchId === item.document_id) setExpandedBatchId(null)
            setSelectedBatchIds(ids => ids.filter(documentId => documentId !== item.document_id))
          }
        }
      }
      await recent.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  function toggleBatchId(id: number) {
    setSelectedBatchIds(prev => (prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]))
  }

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

  async function handleBatchUpload(files: FileList | null) {
    if (!files?.length) return
    setUploading('batch'); setError('')
    const uploadedIds: number[] = []
    try {
      for (const file of Array.from(files)) {
        const created = await upload<Doc>('/api/v1/documents', file)
        uploadedIds.push(created.id)
      }
      await docs.reload()
      setSelectedBatchIds(prev => Array.from(new Set([...prev, ...uploadedIds])))
    } catch (err: any) { setError(err.message) }
    finally {
      setUploading('')
      if (batchInput.current) batchInput.current.value = ''
    }
  }

  function batchPayload() {
    const months = monthsText.split(/[,;\s]+/).map(s => s.trim()).filter(Boolean)
    return {
      nfe_document_ids: selectedBatchIds,
      workbook_document_id: wbDocId ? Number(wbDocId) : null,
      months: months.length ? months : null,
      expected_recipient_cnpj: effectiveCnpj.trim() || null,
    }
  }

  async function runValidation() {
    if (!nfeDocId) { setError('Selecione ou envie o PDF/XML/imagem da NF-e.'); return }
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
      recent.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  async function runBatchValidation() {
    if (!selectedBatchIds.length) { setError('Selecione ou envie ao menos uma NF-e para validar em lote.'); return }
    setBusy(true); setError(''); setBatchResult(null); setExpandedBatchId(null); setCopied(false)
    try {
      const data = await api<BatchResult>('/api/v1/nfe/validate-batch', {
        method: 'POST',
        json: batchPayload(),
      })
      setBatchResult(data)
      recent.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  async function exportBatch(format: 'xlsx' | 'csv') {
    if (!batchResult?.items.length) return
    setExporting(format); setError('')
    try {
      await downloadPost(
        '/api/v1/nfe/export-batch',
        { rows: batchResult.items.map(item => ({
          document_id: item.document_id,
          validation_id: item.result?.validation_id ?? null,
          error_detail: item.error_detail,
        })), format },
        format === 'xlsx' ? 'validacao-nfe-lote.xlsx' : 'validacao-nfe-lote.csv',
      )
    } catch (err: any) { setError(err.message) }
    finally { setExporting('') }
  }

  async function copyStaMessage(text?: string) {
    const msg = text ?? result?.sta_message
    if (!msg) return
    await navigator.clipboard.writeText(msg).catch(() => undefined)
    setCopied(true)
    setTimeout(() => setCopied(false), 2500)
  }

  async function openValidation(id: number) {
    setBusy(true); setError('')
    try {
      const data = await api<ValidationResult>(`/api/v1/nfe/validations/${id}`)
      setResult(data); setMode('single'); setHistoryVersion(version => version + 1)
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  function renderSingleDetails(res: ValidationResult) {
    const protocol = res.summary.sefaz_protocol
    const issuerMessage = protocol?.environment === 'homologation' && res.decision === 'LIBERAR'
      ? res.sta_message.replace('A NF já foi emitida na SEFAZ, conforme o protocolo no XML.', 'A NF está liberada para emissão/coleta.')
      : res.sta_message
    return <>
      <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16, borderLeft: `5px solid ${res.decision === 'LIBERAR' ? '#2e9e6f' : '#d55b5b'}` }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            {res.decision === 'LIBERAR' ? <CheckCircle2 size={26} color="#2e9e6f" /> : <XCircle size={26} color="#d55b5b" />}
            <div>
              <strong style={{ fontSize: 18 }}>
                {res.decision === 'LIBERAR' ? 'LIBERAR NF — Todos os critérios validados' : `INFORMAR AO ${partnerLabel.toUpperCase()} PARA ARRUMAR (${res.errors_count} divergência(s))`}
              </strong>
              <div className="muted" style={{ fontSize: 13 }}>
                NF {res.summary.nf_number || '—'} · Emitente: {res.summary.sta_name || res.summary.emitter_name || '—'} ({res.summary.emitter_cnpj}) {res.summary.sta_code ? `· Cód. ${partnerLabel} ${res.summary.sta_code}` : ''} {res.summary.emitter_uf ? `· ${res.summary.emitter_uf}` : ''}
                {res.summary.months_checked?.length ? ` · Período: ${res.summary.months_checked.join(', ')}` : ''}
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 13 }}>
            <span><strong>Produtos:</strong> {fmtBrl(res.summary.products_total)}</span>
            <span><strong>IPI:</strong> {fmtBrl(res.summary.ipi_total)}</span>
            <span><strong>ICMS:</strong> {fmtBrl(res.summary.icms_total)}</span>
            <span><strong>Total NF:</strong> {fmtBrl(res.summary.invoice_total)}</span>
          </div>
        </div>
      </div>

      {!!res.summary.ai_extracted_fields?.length && <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
        <Badge tone="warning">Dados complementados com IA</Badge>
        <p>Confira os valores no DANFE antes de tomar uma decisão.</p>
      </div>}
      {protocol && <div className="settings-card" role="status" style={{ maxWidth: 'none', marginBottom: 16 }}>
        <Badge tone="warning">{hasProductionProtocol(protocol) ? 'NF-e já emitida na SEFAZ' : 'Protocolo de homologação (teste)'}</Badge>
        <p>Protocolo de autorização no {protocol.source === 'danfe' ? 'DANFE' : 'XML'}: <strong>{protocol.number}</strong>
          {protocol.received_at && <> · Recebido em {new Date(protocol.received_at).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })}</>}</p>
      </div>}
      {res.validation_id != null && <ValidationActions key={`${res.validation_id}-${historyVersion}`} result={res} onReply={recent.reload} onPickupCreated={onPickupCreated} />}
      {res.validation_id != null && res.decision === 'LIBERAR' && onPickupCreated &&
        <PickupEmail key={res.validation_id} validationId={res.validation_id} />}
      <div className="table-card" style={{ marginBottom: 16 }}>
        <table>
          <thead><tr><th>Verificação</th><th>Status</th><th>Encontrado na NF</th><th>Esperado</th><th>Detalhe</th></tr></thead>
          <tbody>
            {res.checks.map((c, idx) => <tr key={idx}>
              <td><strong>{c.field}</strong></td>
              <td><Badge tone={c.status === 'ok' ? 'success' : c.status === 'warning' ? 'warning' : 'danger'}>{c.status === 'ok' ? 'OK' : c.status === 'warning' ? 'Aviso' : 'Erro'}</Badge></td>
              <td>{c.found}</td>
              <td className="muted">{c.expected}</td>
              <td>{c.message}</td>
            </tr>)}
          </tbody>
        </table>
      </div>

      {res.items_comparison.length > 0 && <div className="table-card" style={{ marginBottom: 16 }}>
        <table>
          <thead><tr><th>Código</th><th>Descrição</th><th>Qtd NF</th><th>Qtd Planilha</th><th>Vlr Unit.</th><th>Total NF</th><th>Total Planilha</th><th>NCM</th><th>CST</th><th>CFOP</th><th>Status</th></tr></thead>
          <tbody>
            {res.items_comparison.map((it, idx) => <tr key={idx}>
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

      {(!hasProductionProtocol(protocol) || res.decision !== 'LIBERAR') && <div className="settings-card" style={{ maxWidth: 'none' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <strong>{res.decision === 'LIBERAR' ? `Mensagem de liberação para o ${partnerLabel}` : `Mensagem de correção para enviar ao ${partnerLabel}`}</strong>
          <button type="button" className="secondary-action" onClick={() => copyStaMessage(issuerMessage)}><Copy size={14} /> {copied ? 'Copiado!' : 'Copiar mensagem'}</button>
        </div>
        <pre className="doc-preview" style={{ margin: 0 }}>{issuerMessage}</pre>
      </div>}
    </>
  }

  const expandedItem = batchResult?.items.find(it => it.document_id === expandedBatchId && it.result)

  return <section className="work-page wide">
    <PageHead
      title={validatorTitle}
      subtitle="Lê PDFs, XMLs da SEFAZ e imagens de NF-e (com OCR), valida individualmente ou em lote e exporta relatórios em Excel/CSV."
    >
      <Badge tone="info">{nfeConfig.use_rptg_workbook ? 'Confronto com planilha ativo' : 'Validação fiscal da empresa'}</Badge>
      <CleanupActions clearScreen={clearScreen} clearHistory={isAdmin ? () => removeValidation() : undefined} disabled={working} />
    </PageHead>

    {customInstructions && (
      <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 14, padding: '12px 16px' }}>
        <strong style={{ fontSize: 13 }}>Orientações da empresa:</strong>{' '}
        <span className="muted" style={{ fontSize: 13 }}>{customInstructions}</span>
      </div>
    )}

    <div className="tabs" role="tablist" aria-label="Modo de validação de NF-e">
      <button type="button" role="tab" aria-selected={mode === 'single'} className={`tab ${mode === 'single' ? 'active' : ''}`} onClick={() => { setMode('single'); setError('') }}>
        Validação individual
      </button>
      <button type="button" role="tab" aria-selected={mode === 'batch'} className={`tab ${mode === 'batch' ? 'active' : ''}`} onClick={() => { setMode('batch'); setError('') }}>
        Validação em lote (Excel / CSV)
      </button>
    </div>

    {Array.isArray(recent.data) && recent.data.length > 0 && <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
      <label className="field-label" htmlFor="recent-validations">Validações recentes</label>
      <select id="recent-validations" className="settings-input" disabled={working} value={mode === 'single' ? result?.validation_id ?? '' : ''}
        onChange={event => { if (event.target.value) openValidation(Number(event.target.value)) }}>
        <option value="">Selecione para consultar o resultado e o histórico de envios...</option>
        {recent.data.map(row => <option key={row.id} value={row.id}>{row.filename} · {fmtDateTime(row.created_at)} · {replyStatus[row.status]}</option>)}
      </select>
      {mode === 'single' && result?.validation_id != null && <button type="button" className="secondary-action" disabled={working}
        onClick={() => removeValidation(result.validation_id)}><Trash2 size={15} /> Excluir validação</button>}
    </div>}
    <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
      {mode === 'single' ? (
        <div className="form-row">
          <div>
            <label className="field-label">PDF, XML ou imagem da NF-e</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select className="settings-input" style={{ flex: 1, marginBottom: 0 }} value={nfeDocId} onChange={e => setNfeDocId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">Selecione um PDF, XML ou imagem enviado...</option>
                {nfeDocs.map(d => <option key={d.id} value={d.id}>{d.original_name}</option>)}
              </select>
              <button type="button" className="secondary-action" disabled={working} onClick={() => nfeInput.current?.click()}>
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
              <button type="button" className="secondary-action" disabled={working} onClick={() => wbInput.current?.click()}>
                <Upload size={15} /> {uploading === 'wb' ? 'Enviando...' : 'Enviar planilha'}
              </button>
              <input ref={wbInput} type="file" hidden accept=".xlsx,.xlsm" onChange={e => handleUpload('wb', e.target.files)} />
            </div>
          </div>
        </div>
      ) : (
        <>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 10 }}>
            <div>
              <label className="field-label" style={{ marginBottom: 2 }}>Selecione múltiplas NF-es (PDF, XML da SEFAZ ou imagem)</label>
              <span className="muted" style={{ fontSize: 12 }}>{selectedBatchIds.length} nota(s) selecionada(s) para o lote</span>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="secondary-action" disabled={working} onClick={() => batchInput.current?.click()}>
                <Upload size={15} /> {uploading === 'batch' ? 'Enviando notas...' : 'Enviar múltiplas NFs'}
              </button>
              <input ref={batchInput} type="file" multiple hidden accept=".pdf,.xml,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff" onChange={e => handleBatchUpload(e.target.files)} />
              <button type="button" className="secondary-action" disabled={!nfeDocs.length} onClick={() => setSelectedBatchIds(nfeDocs.map(d => d.id))}>
                Selecionar todas ({nfeDocs.length})
              </button>
              {selectedBatchIds.length > 0 && (
                <button type="button" className="secondary-action" onClick={() => setSelectedBatchIds([])}>
                  Limpar seleção
                </button>
              )}
            </div>
          </div>

          {nfeDocs.length > 0 ? (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 8, maxHeight: 200, overflowY: 'auto', padding: 10, borderRadius: 10, border: '1px solid #dfe6ee', marginBottom: 12 }}>
              {nfeDocs.map(d => {
                const checked = selectedBatchIds.includes(d.id)
                return (
                  <label key={d.id} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, cursor: 'pointer', padding: '6px 8px', borderRadius: 8, background: checked ? 'rgba(40, 124, 135, 0.12)' : 'transparent' }}>
                    <input type="checkbox" checked={checked} onChange={() => toggleBatchId(d.id)} />
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={d.original_name}>{d.original_name}</span>
                  </label>
                )
              })}
            </div>
          ) : (
            <div className="muted" style={{ fontSize: 12, marginBottom: 12 }}>Nenhuma NF-e enviada ainda. Clique em "Enviar múltiplas NFs" para começar.</div>
          )}

          <div>
            <label className="field-label">{workbookLabel} (.xlsm / .xlsx) — opcional</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <select className="settings-input" style={{ flex: 1, marginBottom: 0 }} value={wbDocId} onChange={e => setWbDocId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">Sem planilha (validar apenas regras da NF)</option>
                {wbDocs.map(d => <option key={d.id} value={d.id}>{d.original_name}</option>)}
              </select>
              <button type="button" className="secondary-action" disabled={working} onClick={() => wbInput.current?.click()}>
                <Upload size={15} /> {uploading === 'wb' ? 'Enviando...' : 'Enviar planilha'}
              </button>
              <input ref={wbInput} type="file" hidden accept=".xlsx,.xlsm" onChange={e => handleUpload('wb', e.target.files)} />
            </div>
          </div>
        </>
      )}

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

      <div style={{ marginTop: 14, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
        {mode === 'single' ? (
          <button type="button" className="primary-action" disabled={working || !nfeDocId} onClick={runValidation}>
            <FileCheck2 size={16} /> {busy ? 'Validando NF-e...' : 'Validar NF-e'}
          </button>
        ) : (
          <button type="button" className="primary-action" disabled={working || !selectedBatchIds.length} onClick={runBatchValidation}>
            <Layers size={16} /> {busy ? 'Validando lote...' : `Validar lote (${selectedBatchIds.length})`}
          </button>
        )}
        {busy && <span className="muted">Extraindo dados fiscais e aplicando as regras da empresa...</span>}
      </div>
    </div>

    <Alert>{error || docs.error}</Alert>
    {docs.loading && !docs.data && <Loading />}

    {mode === 'single' && result && renderSingleDetails(result)}

    {mode === 'batch' && batchResult && <>
      <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap', fontSize: 13 }}>
            <span><strong>Total:</strong> {batchResult.summary.total}</span>
            <span style={{ color: '#2e9e6f' }}><strong>Liberar:</strong> {batchResult.summary.approved}</span>
            <span style={{ color: '#d55b5b' }}><strong>Corrigir:</strong> {batchResult.summary.needs_correction}</span>
            {batchResult.summary.failed > 0 && <span style={{ color: '#b06a0b' }}><strong>Erros de leitura:</strong> {batchResult.summary.failed}</span>}
            <span><strong>Valor consolidado:</strong> {fmtBrl(batchResult.summary.total_invoice_value)}</span>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button type="button" className="primary-action" disabled={working} onClick={() => exportBatch('xlsx')}>
              <FileSpreadsheet size={15} /> {exporting === 'xlsx' ? 'Gerando Excel...' : 'Exportar Excel (.xlsx)'}
            </button>
            <button type="button" className="secondary-action" disabled={working} onClick={() => exportBatch('csv')}>
              <Download size={15} /> {exporting === 'csv' ? 'Gerando CSV...' : 'Exportar CSV'}
            </button>
          </div>
        </div>
      </div>

      <div className="table-card" style={{ marginBottom: 16 }}>
        <table>
          <thead>
            <tr>
              <th>Status</th>
              <th>NF</th>
              <th>Arquivo</th>
              <th>Fornecedor / Emitente</th>
              <th>Valor Total</th>
              <th>Divergências</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {batchResult.items.map(it => (
              <tr key={it.document_id}>
                <td>
                  <Badge tone={it.decision === 'LIBERAR' ? 'success' : it.decision === 'ERRO' ? 'warning' : 'danger'}>
                    {it.status_label}
                  </Badge>
                  {!!it.result?.summary.ai_extracted_fields?.length && <Badge tone="info">Extração com IA</Badge>}
                  {it.result?.summary.sefaz_protocol && <Badge tone="warning">
                    {hasProductionProtocol(it.result.summary.sefaz_protocol) ? 'Já emitida na SEFAZ' : 'Protocolo de homologação (teste)'}
                  </Badge>}
                </td>
                <td><strong>{it.nf_number || '—'}</strong></td>
                <td>{it.document_name}</td>
                <td>{it.emitter_name || '—'}{it.emitter_cnpj ? <span className="muted block">{it.emitter_cnpj}</span> : null}</td>
                <td>{fmtBrl(it.invoice_total)}</td>
                <td>
                  {it.divergences.length === 0 ? (
                    <span className="muted">Nenhuma</span>
                  ) : (
                    <span>{it.divergences.slice(0, 2).join(' · ')}{it.divergences.length > 2 ? ` (+${it.divergences.length - 2})` : ''}</span>
                  )}
                </td>
                <td className="row-actions">
                  {it.result && (
                    <button type="button" className="secondary-action" onClick={() => setExpandedBatchId(expandedBatchId === it.document_id ? null : it.document_id)}>
                      {expandedBatchId === it.document_id ? 'Ocultar' : 'Detalhes'}
                    </button>
                  )}
                  {it.result?.validation_id != null && <button type="button" className="icon-button danger" disabled={working}
                    title="Excluir validação" aria-label="Excluir validação" onClick={() => removeValidation(it.result?.validation_id)}><Trash2 size={16} /></button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {expandedItem?.result && (
        <div style={{ marginTop: 8 }}>
          <h3 className="sub-title">Detalhes — {expandedItem.document_name}</h3>
          {renderSingleDetails(expandedItem.result)}
        </div>
      )}
    </>}
  </section>
}
