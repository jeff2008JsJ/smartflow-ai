import React, { FormEvent, useState } from 'react'
import { Pencil, Plug, Plus, Send, Trash2 } from 'lucide-react'
import { api, can, User } from '../api'
import { Alert, Badge, Empty, Field, Loading, Modal, PageHead, useAsync } from '../ui'

type Integration = { id: number; name: string; url: string; has_secret: boolean; is_active: boolean; last_status: string }
const EMPTY = { name: '', url: 'https://', secret: '', is_active: true }

export default function Integrations({ user }: { user: User }) {
  const list = useAsync<Integration[]>(() => api('/api/v1/integrations'))
  const [editing, setEditing] = useState<(typeof EMPTY & { id?: number; has_secret?: boolean }) | null>(null)
  const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const manager = can(user, 'manager')

  async function save(e: FormEvent) {
    e.preventDefault(); if (!editing) return
    const { id, has_secret, ...body } = editing
    try { await api(id ? `/api/v1/integrations/${id}` : '/api/v1/integrations', { method: id ? 'PUT' : 'POST', json: body }); setEditing(null); list.reload() }
    catch (err: any) { setError(err.message) }
  }
  async function test(i: Integration) {
    setError(''); setNotice('')
    try { const r = await api(`/api/v1/integrations/${i.id}/test`, { method: 'POST' }); (r.ok ? setNotice : setError)(`${i.name}: ${r.status}`); list.reload() }
    catch (err: any) { setError(err.message) }
  }
  async function remove(i: Integration) {
    if (!confirm(`Excluir a integração "${i.name}"?`)) return
    try { await api(`/api/v1/integrations/${i.id}`, { method: 'DELETE' }); list.reload() } catch (err: any) { setError(err.message) }
  }

  return <section className="work-page wide">
    <PageHead title="Integrações" subtitle="Conecte sistemas externos (ERP, CRM, Zapier, Make, n8n) via webhook com assinatura HMAC.">
      {manager && <button className="primary-action" onClick={() => { setError(''); setEditing({ ...EMPTY }) }}><Plus size={16} /> Nova integração</button>}
    </PageHead>
    <Alert>{error || list.error}</Alert><Alert kind="success">{notice}</Alert>
    {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty icon={<Plug size={21} />} title="Nenhuma integração" text="Cadastre a URL de webhook de outro sistema para recebê-lo nas automações." /> :
      <div className="card-list">{list.data.map(i => <div className="item-card" key={i.id}>
        <div className="item-main"><div className="module-title"><h3>{i.name}</h3>{i.is_active ? <Badge tone="success">Ativa</Badge> : <Badge>Inativa</Badge>}</div>
          <p className="muted mono">{i.url}</p><small className="muted">{i.has_secret ? 'Assinatura HMAC ativada · ' : ''}Último teste: {i.last_status || '—'}</small></div>
        {manager && <div className="row-actions"><button className="secondary-action" onClick={() => test(i)}><Send size={14} /> Testar</button>
          <button className="icon-button" title="Editar" onClick={() => { setError(''); setEditing({ ...i, secret: '' }) }}><Pencil size={16} /></button>
          <button className="icon-button danger" title="Excluir" onClick={() => remove(i)}><Trash2 size={16} /></button></div>}
      </div>)}</div>}
    <div className="settings-card help-card"><h3>Como receber os dados</h3><p className="page-description">O SmartFlow envia um <code>POST</code> JSON. Se houver segredo, o cabeçalho <code>X-SmartFlow-Signature: sha256=…</code> contém o HMAC-SHA256 do corpo, para o sistema de destino validar a origem.</p></div>
    {editing && <Modal title={editing.id ? 'Editar integração' : 'Nova integração'} onClose={() => setEditing(null)}>
      <form onSubmit={save} className="form-grid">
        <Field label="Nome"><input className="settings-input" required minLength={2} maxLength={120} value={editing.name} onChange={e => setEditing({ ...editing, name: e.target.value })} /></Field>
        <Field label="URL do webhook"><input className="settings-input" required type="url" pattern="https?://.+" maxLength={500} value={editing.url} onChange={e => setEditing({ ...editing, url: e.target.value })} /></Field>
        <Field label={editing.has_secret ? 'Segredo HMAC (deixe vazio para manter o atual)' : 'Segredo HMAC (opcional)'}><input className="settings-input" type="password" autoComplete="new-password" maxLength={255} value={editing.secret} onChange={e => setEditing({ ...editing, secret: e.target.value })} /></Field>
        <Field label="Situação"><select className="settings-input" value={editing.is_active ? '1' : '0'} onChange={e => setEditing({ ...editing, is_active: e.target.value === '1' })}><option value="1">Ativa</option><option value="0">Inativa</option></select></Field>
        <Alert>{error}</Alert>
        <div className="modal-actions"><button type="button" className="secondary-action" onClick={() => setEditing(null)}>Cancelar</button><button className="primary-action">Salvar</button></div>
      </form>
    </Modal>}
  </section>
}
