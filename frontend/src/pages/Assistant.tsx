import React, { FormEvent, useEffect, useRef, useState } from 'react'
import { Bot, Globe, ScanText, Send, Trash2 } from 'lucide-react'
import { api, upload, User } from '../api'
import { Alert, CleanupActions, PageHead, useAsync } from '../ui'

type Msg = { id: number; role: 'user' | 'assistant'; content: string; created_at: string }

export default function Assistant({ user, documentId, setDocumentId }: { user: User; documentId: number | null; setDocumentId: (id: number | null) => void }) {
  const status = useAsync<{ configured: boolean; provider: string; web_search_supported?: boolean }>(() => api('/api/v1/assistant/status'))
  const docs = useAsync<{ id: number; original_name: string }[]>(() => api('/api/v1/documents'))
  const history = useAsync<Msg[]>(() => api('/api/v1/assistant/history'))
  const [text, setText] = useState(''); const [sending, setSending] = useState(false); const [uploadingOcr, setUploadingOcr] = useState(false); const [webSearch, setWebSearch] = useState(false); const [error, setError] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [hiddenMessages, setHiddenMessages] = useState<Set<number>>(new Set())
  const visibleMessages = history.data?.filter(message => !hiddenMessages.has(message.id)) ?? []
  const busy = sending || uploadingOcr || deleting
  const end = useRef<HTMLDivElement>(null)
  const ocrInput = useRef<HTMLInputElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [history.data, sending])
  useEffect(() => {
    if (documentId !== null && docs.data && !docs.data.some(doc => doc.id === documentId)) setDocumentId(null)
  }, [docs.data, documentId, setDocumentId])

  async function uploadForOcr(files: FileList | null) {
    const file = files?.[0]
    if (!file) return
    setUploadingOcr(true); setError('')
    try {
      const created = await upload<{ id: number; original_name: string }>('/api/v1/documents', file)
      await docs.reload()
      setDocumentId(created.id)
      if (!text.trim()) setText(`Extraia e organize os dados principais de "${created.original_name}".`)
    } catch (err: any) { setError(err.message) }
    finally { setUploadingOcr(false); if (ocrInput.current) ocrInput.current.value = '' }
  }

  async function send(e: FormEvent) {
    e.preventDefault(); const message = text.trim(); if (!message || busy) return
    setSending(true); setError('')
    const temp: Msg = { id: -Date.now(), role: 'user', content: message, created_at: new Date().toISOString() }
    history.setData([...(history.data ?? []), temp]); setText('')
    try { await api('/api/v1/assistant/chat', { method: 'POST', json: { message, document_id: documentId, web_search: webSearch } }); await history.reload() }
    catch (err: any) { setError(err.message); history.setData(history.data); setText(message) }
    finally { setSending(false) }
  }
  function clearScreen() {
    setText(''); setDocumentId(null); setWebSearch(false); setError('')
    setHiddenMessages(new Set(history.data?.map(message => message.id)))
    if (ocrInput.current) ocrInput.current.value = ''
  }

  async function remove(id?: number) {
    if (!confirm(id === undefined ? 'Excluir todas as conversas da empresa? Esta ação não pode ser desfeita.' : 'Excluir esta mensagem?')) return
    setDeleting(true); setError('')
    try {
      await api(id === undefined ? '/api/v1/assistant/company-history' : `/api/v1/assistant/history/${id}`, { method: 'DELETE' })
      if (id === undefined) {
        clearScreen(); setHiddenMessages(new Set()); history.setData([])
      } else history.setData(history.data?.filter(message => message.id !== id))
      await history.reload()
    } catch (err: any) { setError(err.message) }
    finally { setDeleting(false) }
  }

  return <section className="work-page wide">
    <PageHead title="Assistente de IA" subtitle={`Responde com base nos processos, documentos, OCR e busca na web para ${user.company_name}.`}>
      <CleanupActions clearScreen={clearScreen} clearHistory={user.role === 'admin' ? () => remove() : undefined} disabled={busy || history.loading} />
    </PageHead>
    {status.data && !status.data.configured && <Alert>O assistente ainda não foi configurado no servidor. O administrador deve definir MODEL_PROVIDER (groq, gemini, ollama, openai ou anthropic) e MODEL_API_KEY (quando necessário) no arquivo .env e reiniciar a API.</Alert>}
    <div className="chat">
      <div className="chat-log">
        {hiddenMessages.size > 0 && !!history.data?.some(message => hiddenMessages.has(message.id)) &&
          <button type="button" className="secondary-action" onClick={() => setHiddenMessages(new Set())}>Mostrar mensagens anteriores</button>}
        {!visibleMessages.length && <div className="chat-empty"><Bot size={30} /><p>Pergunte sobre processos em aberto, envie imagens/PDFs para leitura OCR ou ative o botão Web para pesquisar na internet.</p>
          <div className="suggestions">{['Quais processos estão atrasados?', 'Resuma o documento selecionado', 'Pesquise a alíquota atual de ICMS interestadual no Brasil'].map(s => <button key={s} className="chip" onClick={() => setText(s)}>{s}</button>)}</div></div>}
        {visibleMessages.map(m => <div key={m.id} className={`bubble ${m.role}`}>{m.content}
          {m.id > 0 && <div><button type="button" className="icon-button danger" title="Excluir mensagem" aria-label="Excluir mensagem" disabled={busy || history.loading} onClick={() => remove(m.id)}><Trash2 size={14} /></button></div>}
        </div>)}
        {(sending || uploadingOcr) && <div className="bubble assistant typing">{uploadingOcr ? 'Lendo imagem/documento via OCR...' : webSearch ? 'Pesquisando na web...' : 'Pensando...'}</div>}
        <div ref={end} />
      </div>
      <form className="chat-input" onSubmit={send}>
        <select className="settings-input doc-select" value={documentId ?? ''} onChange={e => setDocumentId(e.target.value ? Number(e.target.value) : null)} aria-label="Documento de contexto">
          <option value="">Sem documento</option>{docs.data?.map(d => <option key={d.id} value={d.id}>{d.original_name}</option>)}
        </select>
        <button type="button" className={webSearch ? 'primary-action' : 'secondary-action'} disabled={sending} onClick={() => setWebSearch(v => !v)} title="Ativar/desativar busca na web em tempo real" aria-pressed={webSearch}>
          <Globe size={16} /> {webSearch ? 'Web: ON' : 'Web'}
        </button>
        <button type="button" className="secondary-action" disabled={busy} onClick={() => ocrInput.current?.click()} title="Enviar imagem ou PDF para leitura OCR">
          <ScanText size={16} /> {uploadingOcr ? 'OCR...' : 'OCR'}
        </button>
        <input ref={ocrInput} type="file" hidden accept=".png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff,.pdf" onChange={e => uploadForOcr(e.target.files)} />
        <textarea className="settings-input" rows={2} maxLength={8000} placeholder={webSearch ? 'Busca na web ativada — escreva sua pergunta...' : 'Escreva sua pergunta, ative Web ou clique em OCR...'} value={text} onChange={e => setText(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(e) } }} />
        <button className="primary-action" disabled={busy || !text.trim()} aria-label="Enviar"><Send size={16} /></button>
      </form>
      <Alert>{error || history.error}</Alert>
    </div>
  </section>
}
