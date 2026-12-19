import React, { FormEvent, useState } from 'react'
import { ClipboardList, Pencil, Plus, Trash2 } from 'lucide-react'
import { api, can, fmtDate, User } from '../api'
import { Alert, Badge, CleanupActions, Empty, Field, Loading, Modal, PageHead, useAsync } from '../ui'

type Process = { id: number; title: string; description: string; status: string; priority: string; owner_id: number | null; due_date: string | null; created_at: string; created_by: number | null }
export const STATUS: Record<string, [string, 'neutral' | 'info' | 'danger' | 'success']> = { todo: ['A fazer', 'neutral'], in_progress: ['Em andamento', 'info'], blocked: ['Bloqueado', 'danger'], done: ['Concluído', 'success'] }
const PRIORITY: Record<string, string> = { low: 'Baixa', medium: 'Média', high: 'Alta' }
const EMPTY = { title: '', description: '', status: 'todo', priority: 'medium', owner_id: null as number | null, due_date: '' }

export default function Processes({ user }: { user: User }) {
  const [filter, setFilter] = useState('')
  const list = useAsync<Process[]>(() => api(`/api/v1/processes${filter ? `?status=${filter}` : ''}`), [filter])
  const users = useAsync<{ id: number; name: string }[]>(() => api('/api/v1/users'))
  const [editing, setEditing] = useState<(typeof EMPTY & { id?: number }) | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const today = new Date().toISOString().slice(0, 10)
  const ownerName = (id: number | null) => users.data?.find(u => u.id === id)?.name ?? '—'

  async function save(e: FormEvent) {
    e.preventDefault()
    if (!editing || busy) return
    const { id, ...body } = editing
    setBusy(true); setError('')
    try {
      await api(id ? `/api/v1/processes/${id}` : '/api/v1/processes', { method: id ? 'PUT' : 'POST', json: { ...body, due_date: body.due_date || null } })
      setEditing(null); await list.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  async function quickStatus(p: Process, status: string) {
    setBusy(true); setError('')
    try { await api(`/api/v1/processes/${p.id}`, { method: 'PUT', json: { ...p, status } }); await list.reload() } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  function clearScreen() {
    setEditing(null); setFilter(''); setError('')
  }
  async function remove(p?: Process) {
    if (!confirm(p ? `Excluir o processo "${p.title}"?` : 'Excluir todos os processos da empresa? Esta ação não pode ser desfeita.')) return
    setBusy(true); setError('')
    try {
      await api(`/api/v1/processes/${p?.id ?? 'history'}`, { method: 'DELETE' })
      if (!p || editing?.id === p.id) { setEditing(null); setError('') }
      await list.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }

  return <section className="work-page wide">
    <PageHead title="Processos" subtitle="Responsáveis, prazos e andamento das atividades da empresa.">
      <button className="primary-action" disabled={busy} onClick={() => { setError(''); setEditing({ ...EMPTY }) }}><Plus size={16} /> Novo processo</button>
      <CleanupActions clearScreen={clearScreen} clearHistory={can(user, 'admin') ? () => remove() : undefined} disabled={busy} />
    </PageHead>
    <div className="tabs">{[['', 'Todos'], ...Object.entries(STATUS).map(([k, [l]]) => [k, l])].map(([k, l]) =>
      <button key={k} className={`tab ${filter === k ? 'active' : ''}`} disabled={busy} onClick={() => setFilter(k)}>{l}</button>)}</div>
    <Alert>{error || list.error}</Alert>
    {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty icon={<ClipboardList size={21} />} title="Nenhum processo" text="Crie o primeiro processo ou configure uma automação para gerá-los." /> :
      <div className="table-card"><table><thead><tr><th>Processo</th><th>Status</th><th>Prioridade</th><th>Responsável</th><th>Prazo</th><th /></tr></thead><tbody>
        {list.data.map(p => <tr key={p.id}>
          <td><strong>{p.title}</strong>{p.description && <small className="muted block">{p.description.slice(0, 90)}</small>}</td>
          <td><select className="inline-select" value={p.status} disabled={busy} onChange={e => quickStatus(p, e.target.value)} aria-label="Status">{Object.entries(STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></td>
          <td><Badge tone={p.priority === 'high' ? 'warning' : 'neutral'}>{PRIORITY[p.priority]}</Badge></td>
          <td>{ownerName(p.owner_id)}</td>
          <td className={p.due_date && p.due_date < today && p.status !== 'done' ? 'overdue' : ''}>{fmtDate(p.due_date)}</td>
          <td className="row-actions">
            <button className="icon-button" title="Editar" disabled={busy} onClick={() => { setError(''); setEditing({ ...p, due_date: p.due_date ?? '' }) }}><Pencil size={16} /></button>
            {(p.created_by === user.id || can(user, 'manager')) && <button className="icon-button danger" title="Excluir" disabled={busy} onClick={() => remove(p)}><Trash2 size={16} /></button>}
          </td></tr>)}
      </tbody></table></div>}
    {editing && <Modal title={editing.id ? 'Editar processo' : 'Novo processo'} onClose={() => setEditing(null)}>
      <form onSubmit={save} className="form-grid">
        <Field label="Título"><input className="settings-input" required minLength={2} maxLength={200} value={editing.title} onChange={e => setEditing({ ...editing, title: e.target.value })} /></Field>
        <Field label="Descrição"><textarea className="settings-input textarea" maxLength={5000} value={editing.description} onChange={e => setEditing({ ...editing, description: e.target.value })} /></Field>
        <div className="form-row">
          <Field label="Status"><select className="settings-input" value={editing.status} onChange={e => setEditing({ ...editing, status: e.target.value })}>{Object.entries(STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></Field>
          <Field label="Prioridade"><select className="settings-input" value={editing.priority} onChange={e => setEditing({ ...editing, priority: e.target.value })}>{Object.entries(PRIORITY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        </div>
        <div className="form-row">
          <Field label="Responsável"><select className="settings-input" value={editing.owner_id ?? ''} onChange={e => setEditing({ ...editing, owner_id: e.target.value ? Number(e.target.value) : null })}><option value="">Sem responsável</option>{users.data?.map(u => <option key={u.id} value={u.id}>{u.name}</option>)}</select></Field>
          <Field label="Prazo"><input className="settings-input" type="date" value={editing.due_date} onChange={e => setEditing({ ...editing, due_date: e.target.value })} /></Field>
        </div>
        <Alert>{error}</Alert>
        <div className="modal-actions"><button type="button" className="secondary-action" onClick={() => setEditing(null)}>Cancelar</button><button type="button" className="secondary-action" disabled={busy} onClick={clearScreen}>Limpar tela</button><button className="primary-action" disabled={busy}>Salvar</button></div>
      </form>
    </Modal>}
  </section>
}
