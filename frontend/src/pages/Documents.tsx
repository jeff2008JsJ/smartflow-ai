import React, { useRef, useState } from 'react'
import { Bot, Download, Eye, FileSpreadsheet, ScanText, Trash2, Upload } from 'lucide-react'
import { api, download, fmtDateTime, fmtSize, upload } from '../api'
import { Alert, Badge, CleanupActions, Empty, Loading, Modal, PageHead, useAsync } from '../ui'

type Doc = { id: number; original_name: string; size_bytes: number; analysis: Record<string, any>; created_at: string }
const OCR_EXTS = ['.pdf', '.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff']
const supportsOcr = (name: string) => OCR_EXTS.some(ext => name.toLowerCase().endsWith(ext))

function summary(a: Record<string, any>) {
  const parts: string[] = []
  if (a.type === 'planilha') parts.push(`${a.rows} linhas`, `${a.columns?.length ?? 0} colunas`)
  if (a.pages) parts.push(`${a.pages} páginas`)
  if (a.ocr) parts.push(`OCR${a.ocr_engine ? ` (${a.ocr_engine})` : ''}`)
  if (a.words) parts.push(`${a.words} palavras`)
  return parts.join(' · ')
}

export default function Documents({ askAssistant, isAdmin }: { askAssistant: (docId: number) => void; isAdmin?: boolean }) {
  const list = useAsync<Doc[]>(() => api('/api/v1/documents'))
  const uploadConfig = useAsync<{ max_upload_mb?: number }>(() => api('/api/v1/documents/upload-config'))
  const maxUploadMb = uploadConfig.data?.max_upload_mb ?? 20
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false); const [ocrId, setOcrId] = useState<number | null>(null); const [error, setError] = useState(''); const [dragging, setDragging] = useState(false)
  const [preview, setPreview] = useState<{ doc: Doc; text: string; truncated: boolean } | null>(null)
  const [opening, setOpening] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const working = busy || opening || deleting || ocrId !== null

  async function send(files: FileList | null) {
    if (!files?.length || working) return
    setBusy(true); setError('')
    try { for (const f of Array.from(files)) await upload('/api/v1/documents', f) }
    catch (err: any) { setError(err.message) } finally { setBusy(false); list.reload(); if (input.current) input.current.value = '' }
  }
  async function open(doc: Doc) {
    setOpening(true); setError('')
    try { const t = await api<{ text: string; truncated: boolean }>(`/api/v1/documents/${doc.id}/text`); setPreview({ doc, text: t.text, truncated: t.truncated }) } catch (err: any) { setError(err.message) }
    finally { setOpening(false) }
  }
  async function runOcr(doc: Doc) {
    setOcrId(doc.id); setError('')
    try { await api(`/api/v1/documents/${doc.id}/ocr`, { method: 'POST' }); await list.reload() }
    catch (err: any) { setError(err.message) } finally { setOcrId(null) }
  }
  function clearScreen() {
    setPreview(null); setError(''); setDragging(false)
    if (input.current) input.current.value = ''
  }
  async function remove(doc?: Doc) {
    if (!confirm(doc ? `Excluir "${doc.original_name}"?` : 'Excluir os documentos enviados pela empresa? A planilha de controle configurada e os XMLs vinculados a validações serão mantidos. Esta ação não pode ser desfeita.')) return
    setDeleting(true); setError('')
    try {
      await api(`/api/v1/documents/${doc?.id ?? 'history'}`, { method: 'DELETE' })
      if (!doc || preview?.doc.id === doc.id) clearScreen()
      await list.reload()
    } catch (err: any) { setError(err.message) }
    finally { setDeleting(false) }
  }

  return <section className="work-page wide">
    <PageHead title="Documentos e planilhas" subtitle="Envie arquivos ou imagens para leitura (com OCR), validação e análise com IA.">
      <CleanupActions clearScreen={clearScreen} clearHistory={isAdmin ? () => remove() : undefined} disabled={working} />
    </PageHead>
    <div className={`dropzone ${dragging ? 'over' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)}
      onDrop={e => { e.preventDefault(); setDragging(false); send(e.dataTransfer.files) }} onClick={() => !working && input.current?.click()} role="button" tabIndex={0}>
      <Upload size={22} /><strong>{busy ? 'Enviando e lendo...' : 'Arraste arquivos ou clique para selecionar'}</strong><span>PDF (com OCR), XML (NF-e SEFAZ), imagens PNG/JPG/WEBP/TIFF (OCR), DOCX, XLSX/XLSM, CSV, TXT, MD ou JSON{!uploadConfig.loading && ` · até ${maxUploadMb} MB por arquivo`}</span>
      <input ref={input} type="file" hidden multiple accept=".pdf,.xml,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.docx,.xlsx,.xlsm,.csv,.txt,.md,.json" onChange={e => send(e.target.files)} />
    </div>
    <Alert>{error || list.error}</Alert>
    {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty icon={<FileSpreadsheet size={21} />} title="Nenhum documento" text="Os arquivos enviados ficam isolados no ambiente da sua empresa." /> :
      <div className="table-card"><table><thead><tr><th>Arquivo</th><th>Análise</th><th>Validação</th><th>Tamanho</th><th>Enviado em</th><th /></tr></thead><tbody>
        {list.data.map(d => <tr key={d.id}><td><strong>{d.original_name}</strong></td><td className="muted">{summary(d.analysis)}</td>
          <td>{d.analysis.warnings?.length ? d.analysis.warnings.map((w: string) => <Badge key={w} tone="warning">{w}</Badge>) : <Badge tone="success">Sem alertas</Badge>}</td>
          <td>{fmtSize(d.size_bytes)}</td><td>{fmtDateTime(d.created_at)}</td>
          <td className="row-actions">
            <button className="icon-button" title="Ver conteúdo" disabled={working} onClick={() => open(d)}><Eye size={16} /></button>
            {supportsOcr(d.original_name) && <button className="icon-button" title="Ler texto via OCR" disabled={working} onClick={() => runOcr(d)}><ScanText size={16} /></button>}
            <button className="icon-button" title="Perguntar à IA" onClick={() => askAssistant(d.id)}><Bot size={16} /></button>
            <button className="icon-button" title="Baixar" onClick={() => download(`/api/v1/documents/${d.id}/download`, d.original_name).catch(e => setError(e.message))}><Download size={16} /></button>
            <button className="icon-button danger" title="Excluir" disabled={working} onClick={() => remove(d)}><Trash2 size={16} /></button>
          </td></tr>)}
      </tbody></table></div>}
    {preview && <Modal title={preview.doc.original_name} onClose={() => setPreview(null)}>
      <button type="button" className="secondary-action" onClick={clearScreen}>Limpar tela</button>
      {preview.doc.analysis.columns?.length > 0 && <p className="page-description">Colunas: {preview.doc.analysis.columns.join(', ')}</p>}
      <pre className="doc-preview">{preview.text || 'Nenhum texto extraído deste arquivo.'}</pre>
      {preview.truncated && <p className="login-note">Exibindo apenas o início do conteúdo.</p>}
    </Modal>}
  </section>
}
