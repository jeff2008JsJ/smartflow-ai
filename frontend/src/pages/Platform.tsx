import React, { FormEvent, useState } from 'react'
import { Building2, Pencil, Plus, Trash2 } from 'lucide-react'
import { api, fmtDate } from '../api'
import { Alert, Badge, Field, Loading, Modal, PageHead, useAsync } from '../ui'

const STATUS: Record<string, [string, 'success' | 'info' | 'warning' | 'danger']> = { active: ['Ativa', 'success'], trial: ['Teste', 'info'], past_due: ['Pagamento pendente', 'warning'], suspended: ['Suspensa', 'danger'] }
const NEW = { company_name: '', admin_name: '', admin_email: '', admin_password: '', plan: 'free' }

export default function Platform({ onModulesChanged }: { onModulesChanged?: () => void }) {
  const list = useAsync<any[]>(() => api('/api/v1/platform/companies'))
  const plans = useAsync<any[]>(() => api('/api/v1/plans'))
  const billing = useAsync<any>(() => api('/api/v1/billing/status'))
  const [creating, setCreating] = useState<typeof NEW | null>(null)
  const [editing, setEditing] = useState<any>(null)
  const [deleting, setDeleting] = useState<{ id: number; name: string; billing_provider?: string } | null>(null)
  const [confirmation, setConfirmation] = useState('')
  const [isDeleting, setIsDeleting] = useState(false)
  const [error, setError] = useState('')
  const planOptions = plans.data?.map(p => <option key={p.id} value={p.id}>{p.name}</option>)

  async function create(e: FormEvent) {
    e.preventDefault(); setError('')
    try { await api('/api/v1/platform/companies', { method: 'POST', json: creating }); setCreating(null); list.reload() } catch (err: any) { setError(err.message) }
  }
  async function saveSub(e: FormEvent) {
    e.preventDefault(); setError('')
    try {
      await api(`/api/v1/platform/companies/${editing.id}/subscription`, { method: 'PUT', json: { plan: editing.plan, status: editing.status, current_period_end: editing.current_period_end || null, notes: editing.notes } })
      await api(`/api/v1/platform/companies/${editing.id}/modules`, { method: 'PUT', json: { enabled_modules: { nfe_validator: Boolean(editing.nfe_validator), carrier_pickups: Boolean(editing.carrier_pickups) } } })
      setEditing(null); list.reload(); onModulesChanged?.()
    }
    catch (err: any) { setError(err.message) }
  }
  async function removeCompany(e: FormEvent) {
    e.preventDefault()
    if (!deleting || isDeleting || confirmation !== deleting.name) return
    setError('')
    setIsDeleting(true)
    try {
      await api(`/api/v1/platform/companies/${deleting.id}`, { method: 'DELETE', json: { company_name: confirmation } })
      setDeleting(null)
      list.reload()
    } catch (err: any) { setError(err.message) }
    finally { setIsDeleting(false) }
  }
  const total = list.data?.length ?? 0
  const active = list.data?.filter(c => c.status === 'active').length ?? 0
  const mrr = list.data?.reduce((s, c) => s + (c.status === 'active' ? plans.data?.find(p => p.id === c.plan)?.price_brl ?? 0 : 0), 0) ?? 0

  return <section className="work-page wide">
    <PageHead title="Administração SaaS" subtitle="Clientes, planos, assinaturas e módulos opcionais por empresa.">
      <button className="primary-action" onClick={() => { setError(''); setCreating({ ...NEW }) }}><Plus size={16} /> Novo cliente</button>
    </PageHead>
    <section className="metrics three">
      <div className="metric"><span>Empresas clientes</span><strong>{total}</strong><small>Total cadastrado</small></div>
      <div className="metric"><span>Assinaturas ativas</span><strong>{active}</strong><small>{total - active} em outras situações</small></div>
      <div className="metric"><span>Receita mensal estimada</span><strong>R$ {mrr.toLocaleString('pt-BR')}</strong><small>Planos com preço fixo</small></div>
    </section>
    {billing.data && <div className="settings-card" style={{ marginBottom: 16 }}>
      <div className="module-title">
        <h3>Gateways de cobrança</h3>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <Badge tone={billing.data.asaas?.configured ? 'success' : 'warning'}>
            Asaas (Pix, Boleto e Cartão em R$): {billing.data.asaas?.configured ? `Ativo (${billing.data.asaas.environment === 'production' ? 'Produção' : 'Sandbox'})` : 'Não configurado'}
          </Badge>
          <Badge tone={billing.data.stripe?.configured ? 'success' : 'warning'}>
            Stripe (Cartão): {billing.data.stripe?.configured ? 'Ativo' : 'Não configurado'}
          </Badge>
        </div>
      </div>
      <p className="page-description" style={{ margin: 0 }}>
        Configure <code>ASAAS_API_KEY</code> / <code>ASAAS_WEBHOOK_TOKEN</code> para Pix, boleto e cartão em reais ou <code>STRIPE_SECRET_KEY</code> para cobrança via Stripe.
      </p>
    </div>}
    <Alert>{!creating && !editing && !deleting ? error || list.error : ''}</Alert>
    {!list.data ? <Loading /> : <div className="table-card"><table><thead><tr><th>Empresa</th><th>Plano</th><th>Cobrança</th><th>Situação</th><th>Módulos</th><th>Usuários</th><th>Automações</th><th>Documentos</th><th>IA no mês</th><th>Cliente desde</th><th /></tr></thead><tbody>
      {list.data.map(c => <tr key={c.id}><td><strong><Building2 size={14} /> {c.name}</strong>{c.notes && <small className="muted block">{c.notes}</small>}</td><td>{c.plan_name}</td>
        <td>{c.billing_provider === 'asaas' ? <Badge tone="info">Asaas (R$)</Badge> : c.billing_provider === 'stripe' ? <Badge tone="info">Stripe</Badge> : <Badge>Manual</Badge>}</td>
        <td><Badge tone={STATUS[c.status][1]}>{STATUS[c.status][0]}</Badge></td>
        <td>{c.enabled_modules?.nfe_validator && <Badge tone="info">Validador NF-e</Badge>}{c.enabled_modules?.carrier_pickups && <Badge tone="info">Coletas e Transportadoras</Badge>}
          {!c.enabled_modules?.nfe_validator && !c.enabled_modules?.carrier_pickups && <Badge>Padrão</Badge>}</td>
        <td>{c.usage.users}/{c.limits.users ?? '∞'}</td><td>{c.usage.automations}/{c.limits.automations ?? '∞'}</td><td>{c.usage.documents}/{c.limits.documents ?? '∞'}</td><td>{c.usage.ai_messages_month}/{c.limits.ai_messages_month ?? '∞'}</td>
        <td>{fmtDate(c.created_at)}</td><td className="row-actions"><button className="icon-button" title="Editar assinatura e módulos" onClick={() => { setError(''); setEditing({ ...c, current_period_end: c.current_period_end ?? '', nfe_validator: Boolean(c.enabled_modules?.nfe_validator), carrier_pickups: Boolean(c.enabled_modules?.carrier_pickups) }) }}><Pencil size={16} /></button>
          {c.can_delete && <button className="icon-button danger" title="Excluir empresa" aria-label={`Excluir empresa ${c.name}`} onClick={() => { setError(''); setConfirmation(''); setDeleting(c) }}><Trash2 size={16} /></button>}
        </td></tr>)}
    </tbody></table></div>}
    {creating && <Modal title="Novo cliente" onClose={() => setCreating(null)}><form className="form-grid" onSubmit={create}>
      <Field label="Nome da empresa"><input className="settings-input" required minLength={2} value={creating.company_name} onChange={e => setCreating({ ...creating, company_name: e.target.value })} /></Field>
      <div className="form-row"><Field label="Nome do administrador"><input className="settings-input" required minLength={2} value={creating.admin_name} onChange={e => setCreating({ ...creating, admin_name: e.target.value })} /></Field>
        <Field label="E-mail do administrador"><input className="settings-input" type="email" required value={creating.admin_email} onChange={e => setCreating({ ...creating, admin_email: e.target.value })} /></Field></div>
      <div className="form-row"><Field label="Senha inicial (mín. 10)"><input className="settings-input" type="password" autoComplete="new-password" minLength={10} required value={creating.admin_password} onChange={e => setCreating({ ...creating, admin_password: e.target.value })} /></Field>
        <Field label="Plano"><select className="settings-input" value={creating.plan} onChange={e => setCreating({ ...creating, plan: e.target.value })}>{planOptions}</select></Field></div>
      <Alert>{error}</Alert>
      <div className="modal-actions"><button type="button" className="secondary-action" onClick={() => setCreating(null)}>Cancelar</button><button className="primary-action">Criar cliente</button></div>
    </form></Modal>}
    {editing && <Modal title={`Assinatura e módulos · ${editing.name}`} onClose={() => setEditing(null)}><form className="form-grid" onSubmit={saveSub}>
      <div className="form-row"><Field label="Plano"><select className="settings-input" value={editing.plan} onChange={e => setEditing({ ...editing, plan: e.target.value })}>{planOptions}</select></Field>
        <Field label="Situação"><select className="settings-input" value={editing.status} onChange={e => setEditing({ ...editing, status: e.target.value })}>{Object.entries(STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select></Field></div>
      <Field label="Vigente até"><input className="settings-input" type="date" value={editing.current_period_end} onChange={e => setEditing({ ...editing, current_period_end: e.target.value })} /></Field>
      <Field label="Observações internas"><input className="settings-input" maxLength={500} value={editing.notes} onChange={e => setEditing({ ...editing, notes: e.target.value })} /></Field>
      <label className="cookie-row" style={{ marginBottom: 12 }}>
        <div><strong>Módulo Validador de NF-e</strong><span>Exibe a aba Validador NF-e para esta empresa (cada cliente configura suas próprias regras fiscais em Configurações &gt; Módulos).</span></div>
        <input type="checkbox" checked={Boolean(editing.nfe_validator)} onChange={e => setEditing({ ...editing, nfe_validator: e.target.checked })} />
      </label>
      <label className="cookie-row" style={{ marginBottom: 12 }}>
        <div><strong>Módulo Coletas e Transportadoras</strong><span>Exibe a aba para cadastro e acompanhamento de coletas desta empresa.</span></div>
        <input type="checkbox" checked={Boolean(editing.carrier_pickups)} onChange={e => setEditing({ ...editing, carrier_pickups: e.target.checked })} />
      </label>
      {editing.status === 'suspended' && <p className="login-note">Usuários de empresas suspensas não conseguem usar os módulos até a reativação.</p>}
      <Alert>{error}</Alert>
      <div className="modal-actions"><button type="button" className="secondary-action" onClick={() => setEditing(null)}>Cancelar</button><button className="primary-action">Salvar</button></div>
    </form></Modal>}
    {deleting && <Modal title={`Excluir empresa · ${deleting.name}`} onClose={() => { if (!isDeleting) { setDeleting(null); setError('') } }}>
      <form className="form-grid" onSubmit={removeCompany}>
        <p>A empresa <strong>{deleting.name}</strong>, seus usuários, dados e arquivos serão excluídos permanentemente. Esta ação não pode ser desfeita.</p>
        {deleting.billing_provider && <p>A exclusão não cancela cobranças no gateway de pagamento.</p>}
        <Field label="Digite o nome da empresa para confirmar">
          <input className="settings-input" autoComplete="off" value={confirmation} disabled={isDeleting} onChange={e => setConfirmation(e.target.value)} />
        </Field>
        <Alert>{error}</Alert>
        <div className="modal-actions">
          <button type="button" className="secondary-action" disabled={isDeleting} onClick={() => { setDeleting(null); setError('') }}>Cancelar</button>
          <button className="primary-action danger-action" disabled={isDeleting || confirmation !== deleting.name}>{isDeleting ? 'Excluindo...' : 'Excluir empresa'}</button>
        </div>
      </form>
    </Modal>}
  </section>
}
