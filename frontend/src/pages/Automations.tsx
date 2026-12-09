import React, { FormEvent, useState } from 'react'
import { History, Pencil, Play, Plus, Trash2, Workflow } from 'lucide-react'
import { api, can, fmtDateTime, User } from '../api'
import { Alert, Badge, Empty, Field, Loading, Modal, PageHead, useAsync } from '../ui'

type Automation = { id: number; name: string; description: string; trigger_type: 'manual' | 'schedule'; interval_minutes: number | null; action_type: 'create_process' | 'webhook' | 'log'; action_config: Record<string, any>; minutes_saved: number; is_active: boolean; last_run_at: string | null; next_run_at: string | null }
type Run = { id: number; automation_id: number; trigger: string; status: string; output: string; started_at: string }
const ACTIONS = { create_process: 'Criar processo', webhook: 'Enviar webhook (integração)', log: 'Registrar mensagem' }
const INTERVALS: [number, string][] = [[5, 'A cada 5 minutos'], [15, 'A cada 15 minutos'], [60, 'A cada hora'], [360, 'A cada 6 horas'], [1440, 'Diariamente'], [10080, 'Semanalmente']]
const EMPTY: Omit<Automation, 'id' | 'last_run_at' | 'next_run_at'> = { name: '', description: '', trigger_type: 'manual', interval_minutes: 1440, action_type: 'create_process', action_config: { title: '', priority: 'medium' }, minutes_saved: 10, is_active: true }

export default function Automations({ user }: { user: User }) {
  const list = useAsync<Automation[]>(() => api('/api/v1/automations'))
  const runs = useAsync<Run[]>(() => api('/api/v1/automations/runs'))
  const integrations = useAsync<{ id: number; name: string }[]>(() => api('/api/v1/integrations'))
  const [editing, setEditing] = useState<(typeof EMPTY & { id?: number }) | null>(null)
  const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const manager = can(user, 'manager')
  const name = (id: number) => list.data?.find(a => a.id === id)?.name ?? `#${id}`
  const cfg = (k: string, v: any) => editing && setEditing({ ...editing, action_config: { ...editing.action_config, [k]: v } })

  async function save(e: FormEvent) {
    e.preventDefault(); if (!editing) return
    const { id, ...body } = editing
    try {
      await api(id ? `/api/v1/automations/${id}` : '/api/v1/automations', { method: id ? 'PUT' : 'POST', json: { ...body, interval_minutes: body.trigger_type === 'schedule' ? body.interval_minutes ?? 1440 : null } })
      setEditing(null); list.reload()
    } catch (err: any) { setError(err.message) }
  }
  async function run(a: Automation) {
    setError(''); setNotice('')
    try { const r = await api<Run>(`/api/v1/automations/${a.id}/run`, { method: 'POST' }); setNotice(`${a.name}: ${r.status === 'success' ? 'executada com sucesso' : 'falhou'} — ${r.output}`); list.reload(); runs.reload() }
    catch (err: any) { setError(err.message) }
  }
  async function remove(a: Automation) {
    if (!confirm(`Excluir a automação "${a.name}" e seu histórico?`)) return
    try { await api(`/api/v1/automations/${a.id}`, { method: 'DELETE' }); list.reload(); runs.reload() } catch (err: any) { setError(err.message) }
  }
  const trigger = (a: Automation) => a.trigger_type === 'manual' ? 'Manual' : INTERVALS.find(([m]) => m === a.interval_minutes)?.[1] ?? `A cada ${a.interval_minutes} min`

  return <section className="work-page wide">
    <PageHead title="Automações" subtitle="Tarefas executadas manualmente ou por agendamento, com histórico de execução.">
      {manager && <button className="primary-action" onClick={() => { setError(''); setEditing({ ...EMPTY, action_config: { ...EMPTY.action_config } }) }}><Plus size={16} /> Nova automação</button>}
    </PageHead>
    <Alert>{error || list.error}</Alert><Alert kind="success">{notice}</Alert>
    {list.loading && !list.data ? <Loading /> : !list.data?.length ? <Empty icon={<Workflow size={21} />} title="Nenhuma automação" text={manager ? 'Crie uma automação para gerar processos, chamar sistemas externos ou registrar rotinas.' : 'Peça a um gestor para configurar automações.'} /> :
      <div className="card-list">{list.data.map(a => <div className="item-card" key={a.id}>
        <div className="item-main"><div className="module-title"><h3>{a.name}</h3>{a.is_active ? <Badge tone="success">Ativa</Badge> : <Badge>Pausada</Badge>}</div>
          <p className="muted">{ACTIONS[a.action_type]} · {trigger(a)}{a.minutes_saved ? ` · economiza ${a.minutes_saved} min/execução` : ''}</p>
          <small className="muted">Última execução: {fmtDateTime(a.last_run_at)}{a.next_run_at && ` · Próxima: ${fmtDateTime(a.next_run_at)}`}</small></div>
        <div className="row-actions">
          <button className="secondary-action" onClick={() => run(a)}><Play size={14} /> Executar agora</button>
          {manager && <><button className="icon-button" title="Editar" onClick={() => { setError(''); setEditing({ ...a }) }}><Pencil size={16} /></button><button className="icon-button danger" title="Excluir" onClick={() => remove(a)}><Trash2 size={16} /></button></>}
        </div></div>)}</div>}
    <div className="section-head"><div><h2><History size={16} /> Histórico de execuções</h2><p>Últimas 100 execuções</p></div></div>
    {!runs.data?.length ? <p className="page-description">Nenhuma execução registrada.</p> :
      <div className="table-card"><table><thead><tr><th>Data</th><th>Automação</th><th>Origem</th><th>Resultado</th><th>Detalhes</th></tr></thead><tbody>
        {runs.data.map(r => <tr key={r.id}><td>{fmtDateTime(r.started_at)}</td><td>{name(r.automation_id)}</td><td>{r.trigger === 'schedule' ? 'Agendada' : 'Manual'}</td>
          <td><Badge tone={r.status === 'success' ? 'success' : 'danger'}>{r.status === 'success' ? 'Sucesso' : 'Falha'}</Badge></td><td className="muted">{r.output.slice(0, 120)}</td></tr>)}
      </tbody></table></div>}
    {editing && <Modal title={editing.id ? 'Editar automação' : 'Nova automação'} onClose={() => setEditing(null)}>
      <form onSubmit={save} className="form-grid">
        <Field label="Nome"><input className="settings-input" required minLength={2} maxLength={160} value={editing.name} onChange={e => setEditing({ ...editing, name: e.target.value })} /></Field>
        <Field label="Descrição (opcional)"><input className="settings-input" maxLength={2000} value={editing.description} onChange={e => setEditing({ ...editing, description: e.target.value })} /></Field>
        <div className="form-row">
          <Field label="Quando executar"><select className="settings-input" value={editing.trigger_type} onChange={e => setEditing({ ...editing, trigger_type: e.target.value as any })}><option value="manual">Manualmente</option><option value="schedule">Por agendamento</option></select></Field>
          {editing.trigger_type === 'schedule' && <Field label="Frequência"><select className="settings-input" value={editing.interval_minutes ?? 1440} onChange={e => setEditing({ ...editing, interval_minutes: Number(e.target.value) })}>{INTERVALS.map(([m, l]) => <option key={m} value={m}>{l}</option>)}</select></Field>}
        </div>
        <Field label="Ação"><select className="settings-input" value={editing.action_type} onChange={e => setEditing({ ...editing, action_type: e.target.value as any, action_config: {} })}>{Object.entries(ACTIONS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        {editing.action_type === 'create_process' && <>
          <Field label="Título do processo criado (use {data} para a data)"><input className="settings-input" required value={editing.action_config.title ?? ''} onChange={e => cfg('title', e.target.value)} placeholder="Conferência de caixa {data}" /></Field>
          <div className="form-row"><Field label="Prioridade"><select className="settings-input" value={editing.action_config.priority ?? 'medium'} onChange={e => cfg('priority', e.target.value)}><option value="low">Baixa</option><option value="medium">Média</option><option value="high">Alta</option></select></Field>
            <Field label="Descrição"><input className="settings-input" value={editing.action_config.description ?? ''} onChange={e => cfg('description', e.target.value)} /></Field></div>
        </>}
        {editing.action_type === 'webhook' && <>
          <Field label="Integração"><select className="settings-input" required value={editing.action_config.integration_id ?? ''} onChange={e => cfg('integration_id', Number(e.target.value))}><option value="">Selecione...</option>{integrations.data?.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select></Field>
          {!integrations.data?.length && <p className="login-note">Cadastre uma integração no módulo Integrações primeiro.</p>}
          <Field label="Mensagem enviada"><input className="settings-input" value={editing.action_config.message ?? ''} onChange={e => cfg('message', e.target.value)} /></Field>
        </>}
        {editing.action_type === 'log' && <Field label="Mensagem registrada"><input className="settings-input" value={editing.action_config.message ?? ''} onChange={e => cfg('message', e.target.value)} placeholder="Backup verificado em {data}" /></Field>}
        <div className="form-row">
          <Field label="Minutos economizados por execução"><input className="settings-input" type="number" min={0} max={10000} value={editing.minutes_saved} onChange={e => setEditing({ ...editing, minutes_saved: Number(e.target.value) })} /></Field>
          <Field label="Situação"><select className="settings-input" value={editing.is_active ? '1' : '0'} onChange={e => setEditing({ ...editing, is_active: e.target.value === '1' })}><option value="1">Ativa</option><option value="0">Pausada</option></select></Field>
        </div>
        <Alert>{error}</Alert>
        <div className="modal-actions"><button type="button" className="secondary-action" onClick={() => setEditing(null)}>Cancelar</button><button className="primary-action">Salvar</button></div>
      </form>
    </Modal>}
  </section>
}
