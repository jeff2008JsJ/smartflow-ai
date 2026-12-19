import React, { FormEvent, useState } from 'react'
import { Bell, Copy, CreditCard, ImageUp, Mail, RefreshCw, Send, Sparkles, Trash2, UserPlus } from 'lucide-react'
import { api, assetUrl, AuthResponse, Branding, fmtDate, fmtDateTime, roleLabel, token, upload, User } from '../api'
import { Alert, Badge, Field, Loading, useAsync } from '../ui'
import { UsageBars } from './Reports'

type Tab = 'Identidade visual' | 'Módulos' | 'E-mail / Outlook' | 'Alertas' | 'Usuários' | 'Plano' | 'Minha conta' | 'Auditoria'

function BrandingTab({ user, branding, onSaved }: { user: User; branding: Branding; onSaved: (b: Branding) => void }) {
  const [form, setForm] = useState(branding)
  const [saving, setSaving] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const admin = user.role === 'admin'
  async function save() {
    setSaving(true); setError(''); setNotice('')
    try { const b = await api<Branding>('/api/v1/company/branding', { method: 'PUT', json: form }); onSaved(b); setForm(b); setNotice('Identidade visual salva no banco de dados.') }
    catch (err: any) { setError(err.message) } finally { setSaving(false) }
  }
  async function sendLogo(file?: File) {
    if (!file) return
    setSaving(true); setError(''); setNotice('')
    try { const b = await upload<Branding>('/api/v1/company/branding/logo', file); onSaved(b); setForm(f => ({ ...f, logo_url: b.logo_url })); setNotice('Logotipo enviado e salvo.') }
    catch (err: any) { setError(err.message) } finally { setSaving(false) }
  }
  return <div className="settings-card">
    <label className="field-label" htmlFor="brand-name">Nome exibido</label>
    <input className="settings-input" id="brand-name" value={form.brand_name} onChange={e => setForm({ ...form, brand_name: e.target.value })} maxLength={80} disabled={!admin} />
    <label className="field-label" htmlFor="logo-url">Logotipo</label>
    <div className="logo-row">
      <input className="settings-input" id="logo-url" value={form.logo_url} onChange={e => setForm({ ...form, logo_url: e.target.value })} placeholder="https://suaempresa.com/logo.png" maxLength={500} disabled={!admin} />
      {admin && <label className="secondary-action file-button"><ImageUp size={14} /> Enviar arquivo<input type="file" hidden accept=".png,.jpg,.jpeg,.webp,.gif" onChange={e => sendLogo(e.target.files?.[0])} /></label>}
    </div>
    <div className="color-fields">
      <div><label className="field-label" htmlFor="primary-color">Cor principal</label><input id="primary-color" type="color" value={form.primary_color} onChange={e => setForm({ ...form, primary_color: e.target.value })} disabled={!admin} /></div>
      <div><label className="field-label" htmlFor="accent-color">Cor de destaque</label><input id="accent-color" type="color" value={form.accent_color} onChange={e => setForm({ ...form, accent_color: e.target.value })} disabled={!admin} /></div>
    </div>
    <div className="brand-preview" style={{ background: `linear-gradient(110deg,${form.primary_color},${form.accent_color})` }}>{form.logo_url ? <img src={assetUrl(form.logo_url)} alt="Prévia do logotipo" /> : <Sparkles />}<strong>{form.brand_name || 'Nome da plataforma'}</strong><span>{user.company_name}</span></div>
    {admin ? <button className="login-submit settings-save" type="button" onClick={save} disabled={saving}>{saving ? 'Salvando...' : 'Salvar identidade visual'}</button>
      : <p className="login-note">Somente administradores podem alterar a identidade visual.</p>}
    <Alert>{error}</Alert><Alert kind="success">{notice}</Alert>
  </div>
}

function UsersTab({ user }: { user: User }) {
  const users = useAsync<{ id: number; name: string; email: string; role: string; created_at: string }[]>(() => api('/api/v1/users'))
  const invites = useAsync<any[]>(() => user.role === 'admin' ? api('/api/v1/users/invitations') : Promise.resolve([]))
  const [email, setEmail] = useState(''); const [role, setRole] = useState('member')
  const [link, setLink] = useState(''); const [emailSent, setEmailSent] = useState(false); const [error, setError] = useState('')
  const admin = user.role === 'admin'
  async function invite(e: FormEvent) {
    e.preventDefault(); setError(''); setLink(''); setEmailSent(false)
    try { const r = await api('/api/v1/users/invitations', { method: 'POST', json: { email, role } }); setLink(r.invite_url); setEmailSent(Boolean(r.email_sent)); setEmail(''); invites.reload() }
    catch (err: any) { setError(err.message) }
  }
  async function act(fn: () => Promise<unknown>) { setError(''); try { await fn(); users.reload(); invites.reload() } catch (err: any) { setError(err.message) } }
  return <>
    {admin && <form className="settings-card invite-form" onSubmit={invite}>
      <h3><UserPlus size={16} /> Convidar pessoa</h3>
      <div className="form-row"><Field label="E-mail"><input className="settings-input" type="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="nome@empresa.com" /></Field>
        <Field label="Perfil"><select className="settings-input" value={role} onChange={e => setRole(e.target.value)}>{Object.entries(roleLabel).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field></div>
      <button className="primary-action">Gerar convite</button>
      {link && <div className="invite-link"><p>{emailSent ? 'Convite enviado por e-mail! Você também pode copiar o link (válido por 7 dias, uso único):' : 'Envie este link para a pessoa (válido por 7 dias, uso único):'}</p><code>{link}</code><button type="button" className="secondary-action" onClick={() => navigator.clipboard.writeText(link)}><Copy size={14} /> Copiar</button></div>}
    </form>}
    <Alert>{error || users.error}</Alert>
    <div className="table-card"><table><thead><tr><th>Nome</th><th>E-mail</th><th>Perfil</th><th>Desde</th><th /></tr></thead><tbody>
      {users.data?.map(u => <tr key={u.id}><td><strong>{u.name}</strong>{u.id === user.id && <small className="muted"> (você)</small>}</td><td>{u.email}</td>
        <td>{admin && u.id !== user.id ? <select className="inline-select" value={u.role} onChange={e => act(() => api(`/api/v1/users/${u.id}/role`, { method: 'PATCH', json: { role: e.target.value } }))}>{Object.entries(roleLabel).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : roleLabel[u.role]}</td>
        <td>{fmtDate(u.created_at)}</td>
        <td className="row-actions">{admin && u.id !== user.id && <button className="icon-button danger" title="Remover" onClick={() => confirm(`Remover ${u.name}?`) && act(() => api(`/api/v1/users/${u.id}`, { method: 'DELETE' }))}><Trash2 size={16} /></button>}</td></tr>)}
    </tbody></table></div>
    {admin && !!invites.data?.length && <><h3 className="sub-title">Convites</h3><div className="table-card"><table><thead><tr><th>E-mail</th><th>Perfil</th><th>Situação</th><th>Expira</th><th /></tr></thead><tbody>
      {invites.data.map(i => <tr key={i.id}><td>{i.email}</td><td>{roleLabel[i.role]}</td><td>{i.accepted_at ? <Badge tone="success">Aceito</Badge> : new Date(i.expires_at + (i.expires_at.endsWith('Z') ? '' : 'Z')) < new Date() ? <Badge>Expirado</Badge> : <Badge tone="info">Pendente</Badge>}</td>
        <td>{fmtDate(i.expires_at)}</td><td className="row-actions">{!i.accepted_at && <button className="icon-button danger" title="Revogar" onClick={() => act(() => api(`/api/v1/users/invitations/${i.id}`, { method: 'DELETE' }))}><Trash2 size={16} /></button>}</td></tr>)}
    </tbody></table></div></>}
  </>
}

type BillingStatus = {
  configured: boolean
  available_plans: string[]
  has_customer: boolean
  any_configured?: boolean
  active_provider?: string
  stripe?: {
    configured: boolean
    available_plans: string[]
    has_customer: boolean
    webhook_configured: boolean
  }
  asaas?: {
    configured: boolean
    environment: 'sandbox' | 'production'
    available_plans: string[]
    prices_brl: Record<string, number>
    has_customer: boolean
    has_subscription: boolean
    webhook_configured: boolean
  }
}

function PlanTab({ user }: { user: User }) {
  const sub = useAsync(() => api('/api/v1/company/subscription'))
  const plans = useAsync<any[]>(() => api('/api/v1/plans'))
  const billing = useAsync<BillingStatus>(() => api('/api/v1/billing/status'))
  const [gatewayOverride, setGatewayOverride] = useState<'asaas' | 'stripe' | null>(null)
  const [asaasMethod, setAsaasMethod] = useState<'UNDEFINED' | 'PIX' | 'BOLETO' | 'CREDIT_CARD'>('UNDEFINED')
  const [cpfCnpj, setCpfCnpj] = useState('')
  const [asaasLink, setAsaasLink] = useState('')
  const [busy, setBusy] = useState(''); const [error, setError] = useState('')
  const [billingMsg] = useState(() => {
    const status = new URLSearchParams(location.search).get('billing')
    if (status) history.replaceState(null, '', location.pathname)
    return status === 'success' ? 'Assinatura processada! O plano será atualizado automaticamente assim que o provedor confirmar.' : status === 'cancel' ? 'Checkout cancelado. Nenhuma cobrança foi realizada.' : ''
  })
  const admin = user.role === 'admin' && !user.is_demo
  const stripeCfg = billing.data?.stripe ?? {
    configured: Boolean(billing.data?.configured),
    available_plans: billing.data?.available_plans ?? [],
    has_customer: Boolean(billing.data?.has_customer),
    webhook_configured: false,
  }
  const asaasCfg = billing.data?.asaas ?? {
    configured: false,
    environment: 'sandbox' as const,
    available_plans: [],
    prices_brl: {},
    has_customer: false,
    has_subscription: false,
    webhook_configured: false,
  }
  const gateway: 'asaas' | 'stripe' = gatewayOverride ?? (asaasCfg.configured ? 'asaas' : stripeCfg.configured ? 'stripe' : 'asaas')
  const setGateway = (g: 'asaas' | 'stripe') => setGatewayOverride(g)

  async function checkoutStripe(plan: string) {
    setBusy(`stripe:${plan}`); setError(''); setAsaasLink('')
    try { const r = await api<{ checkout_url: string }>('/api/v1/billing/checkout', { method: 'POST', json: { plan } }); window.location.href = r.checkout_url }
    catch (err: any) { setError(err.message); setBusy('') }
  }
  async function checkoutAsaas(plan: string) {
    setBusy(`asaas:${plan}`); setError(''); setAsaasLink('')
    try {
      const r = await api<{ checkout_url: string; value_brl: number }>('/api/v1/billing/asaas/checkout', {
        method: 'POST',
        json: { plan, billing_type: asaasMethod, cpf_cnpj: cpfCnpj },
      })
      if (r.checkout_url) {
        setAsaasLink(r.checkout_url)
      }
      sub.reload(); billing.reload()
    } catch (err: any) { setError(err.message) }
    finally { setBusy('') }
  }
  async function openPortal() {
    setBusy('portal'); setError('')
    try { const r = await api<{ portal_url: string }>('/api/v1/billing/portal', { method: 'POST' }); window.location.href = r.portal_url }
    catch (err: any) { setError(err.message); setBusy('') }
  }
  if (!sub.data) return <Loading />
  const s = sub.data
  const anyConfigured = Boolean(stripeCfg.configured || asaasCfg.configured)
  return <>
    <Alert>{error}</Alert>
    <Alert kind="success">{billingMsg}</Alert>
    {asaasLink && <div className="settings-card" style={{ borderColor: '#0f766e', background: '#f0fdfa' }}>
      <strong>Link de pagamento Asaas gerado!</strong>
      <p className="page-description" style={{ marginTop: 4 }}>Conclua o pagamento via Pix, boleto ou cartão no link seguro do Asaas. O plano é ativado automaticamente após a confirmação.</p>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
        <a className="primary-action" href={asaasLink} target="_blank" rel="noreferrer">Abrir fatura no Asaas</a>
        <button type="button" className="secondary-action" onClick={() => navigator.clipboard.writeText(asaasLink)}><Copy size={14} /> Copiar link</button>
      </div>
    </div>}
    <div className="settings-card"><div className="module-title"><h3>Plano {s.plan_name}</h3><Badge tone={s.status === 'active' ? 'success' : 'warning'}>{({ active: 'Ativa', trial: 'Teste', past_due: 'Pagamento pendente', suspended: 'Suspensa' } as any)[s.status]}</Badge></div>
      {s.current_period_end && <p className="page-description">Vigente até {fmtDate(s.current_period_end)}</p>}
      {billing.data?.active_provider && <p className="page-description">Gateway ativo: <strong>{billing.data.active_provider === 'asaas' ? 'Asaas (Pix / Boleto / Cartão em R$)' : 'Stripe'}</strong></p>}
      <UsageBars usage={s.usage} limits={s.limits} />
      {admin && stripeCfg.has_customer && <button type="button" className="secondary-action" onClick={openPortal} disabled={busy === 'portal'}>{busy === 'portal' ? 'Abrindo...' : 'Gerenciar assinatura (Stripe)'}</button>}</div>

    <div className="settings-card">
      <div className="module-title"><h3><CreditCard size={16} /> Forma de cobrança</h3>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <Badge tone={asaasCfg.configured ? 'success' : 'warning'}>Asaas (R$): {asaasCfg.configured ? `Ativo (${asaasCfg.environment === 'production' ? 'Produção' : 'Sandbox'})` : 'Não configurado'}</Badge>
          <Badge tone={stripeCfg.configured ? 'success' : 'warning'}>Stripe: {stripeCfg.configured ? 'Ativo' : 'Não configurado'}</Badge>
        </div>
      </div>
      <div className="tabs" style={{ marginBottom: 12 }}>
        <button type="button" className={`tab ${gateway === 'asaas' ? 'active' : ''}`} onClick={() => setGateway('asaas')}>Asaas (Pix, Boleto e Cartão em R$)</button>
        <button type="button" className={`tab ${gateway === 'stripe' ? 'active' : ''}`} onClick={() => setGateway('stripe')}>Stripe (Cartão recorrente)</button>
      </div>
      {gateway === 'asaas' ? (
        <div className="form-row">
          <Field label="Meio de pagamento preferido (Asaas)">
            <select className="settings-input" value={asaasMethod} onChange={e => setAsaasMethod(e.target.value as any)} disabled={!admin}>
              <option value="UNDEFINED">Cliente escolhe (Pix, Boleto ou Cartão)</option>
              <option value="PIX">Pix recorrente</option>
              <option value="BOLETO">Boleto bancário</option>
              <option value="CREDIT_CARD">Cartão de crédito recorrente</option>
            </select>
          </Field>
          <Field label="CPF ou CNPJ para fatura (opcional)">
            <input className="settings-input" value={cpfCnpj} onChange={e => setCpfCnpj(e.target.value)} placeholder="Somente números (11 ou 14 dígitos)" maxLength={25} disabled={!admin} />
          </Field>
        </div>
      ) : (
        <p className="page-description" style={{ margin: 0 }}>Checkout hospedado pela Stripe com assinatura mensal recorrente no cartão e portal de gerenciamento.</p>
      )}
    </div>

    <div className="plan-grid">{plans.data?.map(p => {
      const asaasVal = asaasCfg.prices_brl?.[p.id]
      return <div key={p.id} className={`settings-card plan ${p.id === s.plan ? 'current' : ''}`}><h3>{p.name}</h3>
        <strong className="price">{p.price_brl === null ? (asaasVal ? `R$ ${asaasVal.toLocaleString('pt-BR', { minimumFractionDigits: 2 })}/mês` : 'Sob consulta') : p.price_brl === 0 ? 'Grátis' : `R$ ${(asaasVal ?? p.price_brl).toLocaleString('pt-BR')}/mês`}</strong>
        <ul>{Object.entries(p.limits).map(([k, v]: any) => <li key={k}>{v ?? 'Ilimitado'} {({ users: 'usuários', automations: 'automações', integrations: 'integrações', documents: 'documentos', storage_mb: 'MB de armazenamento', ai_messages_month: 'mensagens de IA/mês' } as any)[k]}</li>)}</ul>
        {p.id === s.plan ? <Badge tone="info">Plano atual</Badge> : admin && (
          gateway === 'asaas'
            ? (asaasCfg.configured && asaasCfg.available_plans.includes(p.id) && <button type="button" className="primary-action" onClick={() => checkoutAsaas(p.id)} disabled={busy === `asaas:${p.id}`}>{busy === `asaas:${p.id}` ? 'Gerando fatura...' : 'Assinar com Asaas'}</button>)
            : (stripeCfg.configured && stripeCfg.available_plans.includes(p.id) && <button type="button" className="primary-action" onClick={() => checkoutStripe(p.id)} disabled={busy === `stripe:${p.id}`}>{busy === `stripe:${p.id}` ? 'Redirecionando...' : 'Assinar com Stripe'}</button>)
        )}</div>
    })}</div>
    {user.is_demo && <p className="login-note">Assinatura e alteração de cobrança ficam desabilitadas no modo demonstração.</p>}
    {!anyConfigured && <p className="login-note">Cobrança automática via Asaas ou Stripe ainda não está configurada no servidor (.env). Para mudar de plano, entre em contato com o suporte da plataforma.</p>}
  </>
}

function AccountTab({ user }: { user: User }) {
  const [current, setCurrent] = useState(''); const [next, setNext] = useState(''); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault(); setError(''); setNotice('')
    try {
      const res = await api<AuthResponse>('/api/v1/auth/change-password', { method: 'POST', json: { current_password: current, new_password: next } })
      if (res?.access_token) token.set(res.access_token)
      setNotice('Senha alterada. Demais sessões foram encerradas.'); setCurrent(''); setNext('')
    }
    catch (err: any) { setError(err.message) }
  }
  return <form className="settings-card" onSubmit={submit}><h3>{user.name}</h3><p className="page-description">{user.email} · {roleLabel[user.role]}</p>
    <Field label="Senha atual"><input className="settings-input" type="password" autoComplete="current-password" required value={current} onChange={e => setCurrent(e.target.value)} /></Field>
    <Field label="Nova senha (mínimo 10 caracteres)"><input className="settings-input" type="password" autoComplete="new-password" minLength={10} required value={next} onChange={e => setNext(e.target.value)} /></Field>
    <button className="primary-action">Alterar senha</button><Alert>{error}</Alert><Alert kind="success">{notice}</Alert></form>
}

function AuditTab() {
  const log = useAsync<any[]>(() => api('/api/v1/users/audit-log'))
  return <div className="table-card"><table><thead><tr><th>Data</th><th>Usuário</th><th>Ação</th><th>Detalhe</th></tr></thead><tbody>
    {log.data?.map(r => <tr key={r.id}><td>{fmtDateTime(r.created_at)}</td><td>{r.user}</td><td className="mono">{r.action}</td><td className="muted">{r.detail}</td></tr>)}
  </tbody></table></div>
}

function ModulesTab({ user, onChanged }: { user: User; onChanged?: () => void }) {
  const cfgReq = useAsync<any>(() => api('/api/v1/company/modules'))
  const [form, setForm] = useState<any>(null)
  const [saving, setSaving] = useState(false); const [error, setError] = useState(''); const [notice, setNotice] = useState('')
  const admin = user.role === 'admin'

  if (!cfgReq.data) return <Loading />
  const active = Boolean(cfgReq.data.enabled_modules?.nfe_validator)
  const pickupsActive = Boolean(cfgReq.data.enabled_modules?.carrier_pickups)
  const emailFields = [
    ['reply_recipients', 'Destinatários do emissor (separados por vírgula)', 1000],
    ['reply_to', 'E-mail para receber respostas (Reply-To)', 254],
    ['correction_subject', 'Assunto: divergências para correção', 240],
    ['correction_body', 'Mensagem: divergências para correção', 4000],
    ['approval_subject', 'Assunto: autorização de emissão', 240],
    ['approval_body', 'Mensagem: autorização de emissão', 4000],
    ['pickup_subject', 'Assunto: solicitação de coleta', 240],
    ['pickup_body', 'Mensagem: solicitação de coleta', 4000],
    ['correction_guidelines', 'Orientações para correção (opcional; um tópico por linha)', 1000],
    ['email_signature', 'Assinatura de e-mail (opcional)', 1000],
  ] as const
  const nfe = form ?? {
    ...Object.fromEntries(emailFields.map(([key]) => [key, cfgReq.data.nfe_config?.[key] ?? ''])),
    validator_title: cfgReq.data.nfe_config?.validator_title ?? 'Validador de NF-e',
    workbook_label: cfgReq.data.nfe_config?.workbook_label ?? 'Planilha de controle',
    custom_instructions: cfgReq.data.nfe_config?.custom_instructions ?? '',
    recipient_cnpj: cfgReq.data.nfe_config?.recipient_cnpj ?? '',
    allowed_ncms: (cfgReq.data.nfe_config?.allowed_ncms ?? []).join(', '),
    allowed_csts: (cfgReq.data.nfe_config?.allowed_csts ?? []).join(', '),
    ipi_rate: cfgReq.data.nfe_config?.ipi_rate ?? '',
    icms_sp_rate: cfgReq.data.nfe_config?.icms_sp_rate ?? '',
    icms_other_rate: cfgReq.data.nfe_config?.icms_other_rate ?? '',
    require_fob: Boolean(cfgReq.data.nfe_config?.require_fob),
    require_volumes_weight: cfgReq.data.nfe_config?.require_volumes_weight !== false,
    partner_label: cfgReq.data.nfe_config?.partner_label ?? 'fornecedor',
    use_rptg_workbook: Boolean(cfgReq.data.nfe_config?.use_rptg_workbook),
  }
  const set = (patch: any) => setForm({ ...nfe, ...patch })

  function applyPreset(p: any) {
    setForm({
      ...Object.fromEntries(emailFields.map(([key]) => [key, nfe[key]])),
      validator_title: p.validator_title ?? 'Validador de NF-e',
      workbook_label: p.workbook_label ?? 'Planilha de controle',
      custom_instructions: p.custom_instructions ?? '',
      recipient_cnpj: p.recipient_cnpj ?? '',
      allowed_ncms: (p.allowed_ncms ?? []).join(', '),
      allowed_csts: (p.allowed_csts ?? []).join(', '),
      ipi_rate: p.ipi_rate ?? '',
      icms_sp_rate: p.icms_sp_rate ?? '',
      icms_other_rate: p.icms_other_rate ?? '',
      require_fob: Boolean(p.require_fob),
      require_volumes_weight: p.require_volumes_weight !== false,
      partner_label: p.partner_label ?? 'fornecedor',
      use_rptg_workbook: Boolean(p.use_rptg_workbook),
    })
  }

  async function save(e: FormEvent) {
    e.preventDefault(); setSaving(true); setError(''); setNotice('')
    try {
      const splitList = (s: string) => s.split(/[,;\s]+/).map(x => x.trim()).filter(Boolean)
      const toNum = (v: any) => (v === '' || v == null ? null : Number(v))
      await api('/api/v1/company/modules', {
        method: 'PUT',
        json: {
          nfe_config: {
            ...Object.fromEntries(emailFields.map(([key]) => [key, nfe[key]])),
            validator_title: nfe.validator_title.trim() || 'Validador de NF-e',
            workbook_label: nfe.workbook_label.trim() || 'Planilha de controle',
            custom_instructions: nfe.custom_instructions.trim(),
            recipient_cnpj: nfe.recipient_cnpj.trim(),
            allowed_ncms: splitList(nfe.allowed_ncms),
            allowed_csts: splitList(nfe.allowed_csts),
            ipi_rate: toNum(nfe.ipi_rate),
            icms_sp_rate: toNum(nfe.icms_sp_rate),
            icms_other_rate: toNum(nfe.icms_other_rate),
            require_fob: Boolean(nfe.require_fob),
            require_volumes_weight: Boolean(nfe.require_volumes_weight),
            partner_label: nfe.partner_label.trim() || 'fornecedor',
            use_rptg_workbook: Boolean(nfe.use_rptg_workbook),
          },
        },
      })
      await cfgReq.reload(); setForm(null); onChanged?.()
      setNotice('Regras do Validador NF-e salvas para esta empresa.')
    } catch (err: any) { setError(err.message) }
    finally { setSaving(false) }
  }

  return <form className="settings-card" style={{ maxWidth: 820 }} onSubmit={save}>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 10 }}>
      <div>
        <h3 style={{ marginBottom: 4 }}>Validador de NF-e</h3>
        <p className="page-description" style={{ margin: 0 }}>Cada empresa escreve o nome que quiser e configura suas próprias regras fiscais (ou deixa em branco para validação genérica).</p>
      </div>
      <Badge tone={active ? 'success' : 'neutral'}>{active ? 'Ativo nesta empresa' : 'Desativado (ative na Administração SaaS)'}</Badge>
    </div>
    {admin && (
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
        <button type="button" className="secondary-action" onClick={() => applyPreset(cfgReq.data.rptg_preset)}>Aplicar modelo padrão (garantia/peças)</button>
        <button type="button" className="secondary-action" onClick={() => applyPreset({ validator_title: 'Validador de NF-e', workbook_label: 'Planilha de controle', custom_instructions: '', recipient_cnpj: '', allowed_ncms: [], allowed_csts: [], ipi_rate: '', icms_sp_rate: '', icms_other_rate: '', require_fob: false, require_volumes_weight: true, partner_label: 'fornecedor', use_rptg_workbook: false })}>Limpar (Modo genérico)</button>
      </div>
    )}
    <div className="form-row">
      <Field label="Título exibido no validador (escreva o que quiser)"><input className="settings-input" value={nfe.validator_title} onChange={e => set({ validator_title: e.target.value })} placeholder="Ex.: Validador de NF-e, Conferência de Compras..." maxLength={80} disabled={!admin} /></Field>
      <Field label="Nome da planilha de controle (escreva o que quiser)"><input className="settings-input" value={nfe.workbook_label} onChange={e => set({ workbook_label: e.target.value })} placeholder="Ex.: Planilha de controle, Pedidos, Estoque..." maxLength={80} disabled={!admin} /></Field>
    </div>
    <div className="form-row">
      <Field label="CNPJ destinatário esperado (vazio = qualquer CNPJ válido)"><input className="settings-input" value={nfe.recipient_cnpj} onChange={e => set({ recipient_cnpj: e.target.value })} placeholder="00.000.000/0001-00" disabled={!admin} /></Field>
      <Field label="Nome do parceiro na mensagem (ex.: fornecedor, cliente, parceiro)"><input className="settings-input" value={nfe.partner_label} onChange={e => set({ partner_label: e.target.value })} placeholder="fornecedor" disabled={!admin} /></Field>
    </div>
    <div className="form-row">
      <Field label="NCMs permitidos (separados por vírgula; vazio = qualquer 8 dígitos)"><input className="settings-input" value={nfe.allowed_ncms} onChange={e => set({ allowed_ncms: e.target.value })} placeholder="Ex.: 84189900" disabled={!admin} /></Field>
      <Field label="CST / CSOSN permitidos (separados por vírgula; vazio = qualquer)"><input className="settings-input" value={nfe.allowed_csts} onChange={e => set({ allowed_csts: e.target.value })} placeholder="Ex.: 0102, 400, 0900" disabled={!admin} /></Field>
    </div>
    <div className="form-row" style={{ gridTemplateColumns: '1fr 1fr 1fr' }}>
      <Field label="IPI esperado (%) — vazio = livre"><input className="settings-input" type="number" step="0.01" min="0" max="100" value={nfe.ipi_rate} onChange={e => set({ ipi_rate: e.target.value })} placeholder="Ex.: 15" disabled={!admin} /></Field>
      <Field label="ICMS SP (%) — vazio = livre"><input className="settings-input" type="number" step="0.01" min="0" max="100" value={nfe.icms_sp_rate} onChange={e => set({ icms_sp_rate: e.target.value })} placeholder="Ex.: 18" disabled={!admin} /></Field>
      <Field label="ICMS outros estados (%) — vazio = livre"><input className="settings-input" type="number" step="0.01" min="0" max="100" value={nfe.icms_other_rate} onChange={e => set({ icms_other_rate: e.target.value })} placeholder="Ex.: 12" disabled={!admin} /></Field>
    </div>
    <Field label="Observações / instruções livres da empresa (opcional — exibidas no Validador NF-e)">
      <textarea className="settings-input" rows={2} maxLength={1000} value={nfe.custom_instructions} onChange={e => set({ custom_instructions: e.target.value })} placeholder="Ex.: Conferir número do pedido no campo Informações Complementares antes de liberar." disabled={!admin} />
    </Field>
    <div className="cookie-list">
      <label className="cookie-row"><div><strong>Exigir frete FOB (por conta do destinatário)</strong><span>Marca erro quando a NF-e vier como CIF ou sem modalidade FOB.</span></div><input type="checkbox" checked={nfe.require_fob} onChange={e => set({ require_fob: e.target.checked })} disabled={!admin} /></label>
      <label className="cookie-row"><div><strong>Exigir volumes e pesos (líquido e bruto &gt; 0)</strong><span>Valida preenchimento de volumes e se peso bruto &gt;= peso líquido.</span></div><input type="checkbox" checked={nfe.require_volumes_weight} onChange={e => set({ require_volumes_weight: e.target.checked })} disabled={!admin} /></label>
      <label className="cookie-row"><div><strong>Usar confronto com planilha de controle (.xlsm/.xlsx)</strong><span>Exibe o seletor de planilha para confrontar itens, quantidades e valores contra a NF-e.</span></div><input type="checkbox" checked={nfe.use_rptg_workbook} onChange={e => set({ use_rptg_workbook: e.target.checked })} disabled={!admin} /></label>
    </div>
    <h4 className="sub-title">Respostas de NF-e por e-mail</h4>
    <p className="page-description">Use {'{nf_number}'}, {'{partner}'}, {'{company}'} e {'{divergences}'} nos modelos. Sem SMTP, a plataforma prepara a mensagem para envio manual.</p>
    <p className="page-description">No modelo de coleta, use também {'{carrier}'}, {'{carrier_contact}'}, {'{pickup_phone}'}, {'{pickup_address}'}, {'{recipient}'}, {'{delivery_address}'}, {'{volumes}'} e {'{gross_weight}'}. Cadastre os destinatários no módulo Coletas e Transportadoras.</p>
    {emailFields.map(([key, label, limit]) => <Field key={key} label={label}>
      {key.endsWith('_body') || key === 'correction_guidelines' || key === 'email_signature'
        ? <textarea className="settings-input" rows={4} maxLength={limit} value={nfe[key]} onChange={e => set({ [key]: e.target.value })} disabled={!admin} />
        : <input className="settings-input" type={key === 'reply_to' ? 'email' : 'text'} maxLength={limit} value={nfe[key]}
            placeholder={key === 'reply_to' ? 'Em branco: e-mail de quem envia' : undefined}
            onChange={e => set({ [key]: e.target.value })} disabled={!admin} />}
    </Field>)}
    {admin ? <button className="primary-action" disabled={saving}>{saving ? 'Salvando...' : 'Salvar regras da empresa'}</button>
      : <p className="login-note">Somente administradores podem alterar as regras fiscais da empresa.</p>}
    <Alert>{error}</Alert><Alert kind="success">{notice}</Alert>
    <h4 className="sub-title">Coletas e Transportadoras</h4>
    <Badge tone={pickupsActive ? 'success' : 'neutral'}>{pickupsActive ? 'Ativo nesta empresa' : 'Desativado (ative na Administração SaaS)'}</Badge>
  </form>
}

function EmailInboxTab({ user }: { user: User }) {
  const cfgReq = useAsync<any>(() => api('/api/v1/email-inbox/config'))
  const logsReq = useAsync<any[]>(() => api('/api/v1/email-inbox/logs'))
  const docsReq = useAsync<any[]>(() => api('/api/v1/documents'))
  const [draft, setDraft] = useState<any | null>(null)
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const admin = user.role === 'admin'

  if (!cfgReq.data) return cfgReq.error ? <Alert>{cfgReq.error}</Alert> : <Loading />
  const c = draft ?? cfgReq.data
  const set = (patch: Record<string, any>) => setDraft({ ...c, ...patch })
  const wbDocs = (docsReq.data ?? []).filter((d: any) => /\.(xlsx|xlsm)$/i.test(d.original_name || ''))

  async function save(e: FormEvent) {
    e.preventDefault(); setSaving(true); setError(''); setNotice('')
    try {
      const saved = await api('/api/v1/email-inbox/config', {
        method: 'PUT',
        json: {
          enabled: Boolean(c.enabled),
          imap_host: c.imap_host || '',
          imap_port: Number(c.imap_port) || 993,
          imap_use_ssl: Boolean(c.imap_use_ssl),
          imap_username: c.imap_username || '',
          imap_password: password || undefined,
          imap_folder: c.imap_folder || 'INBOX',
          subject_filter: c.subject_filter || '',
          allowed_senders: c.allowed_senders || '',
          poll_interval_minutes: Number(c.poll_interval_minutes) || 5,
          auto_validate_nfe: Boolean(c.auto_validate_nfe),
          workbook_document_id: c.workbook_document_id ? Number(c.workbook_document_id) : null,
        },
      })
      setDraft(saved); setPassword(''); setNotice('Configuração de e-mail salva.')
      cfgReq.reload()
    } catch (err: any) { setError(err.message) }
    finally { setSaving(false) }
  }

  async function syncNow() {
    setSyncing(true); setError(''); setNotice('')
    try {
      const res = await api<any>('/api/v1/email-inbox/sync', { method: 'POST' })
      if (res.errors?.length) setError(res.errors.join('; '))
      else setNotice(`Sincronização concluída: ${res.processed} e-mail(s) processado(s), ${res.skipped} ignorado(s).`)
      logsReq.reload(); cfgReq.reload()
    } catch (err: any) { setError(err.message) }
    finally { setSyncing(false) }
  }

  async function rotateToken() {
    if (!confirm('Gerar nova URL secreta de webhook? A URL anterior deixará de funcionar.')) return
    setError(''); setNotice('')
    try {
      const saved = await api('/api/v1/email-inbox/rotate-token', { method: 'POST' })
      setDraft(saved); setNotice('Nova URL de webhook gerada.'); cfgReq.reload()
    } catch (err: any) { setError(err.message) }
  }

  return <>
    <div className="settings-card" style={{ maxWidth: 860, marginBottom: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
        <h3><Mail size={16} /> Receber anexos do Outlook (Webhook / Power Automate)</h3>
        <Badge tone="info">PDF · XML SEFAZ · Fotos/Prints (OCR) · XLSX/XLSM</Badge>
      </div>
      <p className="page-description" style={{ marginTop: 0 }}>
        No Outlook corporativo (Microsoft 365), crie um fluxo no <strong>Power Automate</strong> ("Quando um novo e-mail chegar" → HTTP POST) apontando para a URL abaixo. Não exige aprovação de TI para OAuth nem liberar IMAP.
      </p>
      <div className="invite-link">
        <code>{c.webhook_url}</code>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="secondary-action" onClick={() => { navigator.clipboard.writeText(c.webhook_url); setNotice('URL copiada.') }}><Copy size={14} /> Copiar URL</button>
          {admin && <button type="button" className="secondary-action" onClick={rotateToken}><RefreshCw size={14} /> Gerar nova URL</button>}
        </div>
      </div>
    </div>

    <form className="settings-card" style={{ maxWidth: 860, marginBottom: 16 }} onSubmit={save}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 10 }}>
        <div>
          <h3 style={{ marginBottom: 4 }}>Leitura direta da caixa de entrada (IMAP)</h3>
          <p className="page-description" style={{ margin: 0 }}>Opcional: conecta direto via IMAP (Outlook.com, Microsoft 365 com IMAP liberado, Gmail ou e-mail corporativo) e importa anexos automaticamente.</p>
        </div>
        <Badge tone={c.enabled ? 'success' : 'neutral'}>{c.enabled ? 'Monitoramento ativo' : 'Desativado'}</Badge>
      </div>
      <div className="form-row">
        <Field label="Servidor IMAP"><input className="settings-input" value={c.imap_host || ''} onChange={e => set({ imap_host: e.target.value })} placeholder="outlook.office365.com" disabled={!admin} /></Field>
        <Field label="Porta IMAP"><input className="settings-input" type="number" value={c.imap_port ?? 993} onChange={e => set({ imap_port: Number(e.target.value) })} disabled={!admin} /></Field>
      </div>
      <div className="form-row">
        <Field label="E-mail / Usuário IMAP"><input className="settings-input" value={c.imap_username || ''} onChange={e => set({ imap_username: e.target.value })} placeholder="fiscal@suaempresa.com.br" disabled={!admin} /></Field>
        <Field label={c.has_password ? 'Senha / Senha de app (já salva — preencha só para trocar)' : 'Senha / Senha de app'}><input className="settings-input" type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="••••••••" disabled={!admin} /></Field>
      </div>
      <div className="form-row" style={{ gridTemplateColumns: '1fr 1fr 1fr' }}>
        <Field label="Pasta IMAP"><input className="settings-input" value={c.imap_folder || 'INBOX'} onChange={e => set({ imap_folder: e.target.value })} placeholder="INBOX" disabled={!admin} /></Field>
        <Field label="Filtrar por assunto (opcional)"><input className="settings-input" value={c.subject_filter || ''} onChange={e => set({ subject_filter: e.target.value })} placeholder="Ex.: NF, DANFE" disabled={!admin} /></Field>
        <Field label="Intervalo (minutos)"><input className="settings-input" type="number" min={1} max={1440} value={c.poll_interval_minutes ?? 5} onChange={e => set({ poll_interval_minutes: Number(e.target.value) })} disabled={!admin} /></Field>
      </div>
      <div className="form-row">
        <Field label="Remetentes permitidos (opcional, separados por vírgula)"><input className="settings-input" value={c.allowed_senders || ''} onChange={e => set({ allowed_senders: e.target.value })} placeholder="Ex.: @fornecedor.com.br, notas@parceiro.com" disabled={!admin} /></Field>
        <Field label="Planilha de controle para auto-validação NF-e (opcional)">
          <select className="settings-input" value={c.workbook_document_id ?? ''} onChange={e => set({ workbook_document_id: e.target.value ? Number(e.target.value) : null })} disabled={!admin}>
            <option value="">Sem planilha (validar apenas regras da empresa)</option>
            {wbDocs.map((d: any) => <option key={d.id} value={d.id}>{d.original_name}</option>)}
          </select>
        </Field>
      </div>
      <div className="cookie-list">
        <label className="cookie-row"><div><strong>Ativar verificação automática da caixa IMAP</strong><span>Verifica e-mails não lidos periodicamente e baixa PDF, XML, imagens (OCR) e planilhas.</span></div><input type="checkbox" checked={Boolean(c.enabled)} onChange={e => set({ enabled: e.target.checked })} disabled={!admin} /></label>
        <label className="cookie-row"><div><strong>Usar SSL/TLS (recomendado)</strong><span>Conexão criptografada na porta 993.</span></div><input type="checkbox" checked={Boolean(c.imap_use_ssl)} onChange={e => set({ imap_use_ssl: e.target.checked })} disabled={!admin} /></label>
        <label className="cookie-row"><div><strong>Validar NF-e automaticamente ao receber anexo</strong><span>Quando o Validador NF-e estiver ativo, valida PDFs, XMLs e fotos/prints assim que chegarem.</span></div><input type="checkbox" checked={Boolean(c.auto_validate_nfe)} onChange={e => set({ auto_validate_nfe: e.target.checked })} disabled={!admin} /></label>
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
        {admin && <button className="primary-action" disabled={saving}>{saving ? 'Salvando...' : 'Salvar configuração'}</button>}
        <button type="button" className="secondary-action" disabled={syncing || !c.imap_host} onClick={syncNow}><RefreshCw size={14} /> {syncing ? 'Sincronizando...' : 'Sincronizar IMAP agora'}</button>
        {c.last_polled_at && <span className="muted" style={{ fontSize: 12 }}>Última verificação: {fmtDateTime(c.last_polled_at)}</span>}
      </div>
      {c.last_error && <Alert>{`Último erro IMAP: ${c.last_error}`}</Alert>}
      <Alert>{error}</Alert><Alert kind="success">{notice}</Alert>
    </form>

    <h3 className="sub-title">E-mails e anexos recebidos</h3>
    <div className="table-card"><table><thead><tr><th>Quando</th><th>Origem</th><th>Remetente</th><th>Assunto</th><th>Anexos</th><th>Validação NF-e</th></tr></thead><tbody>
      {!logsReq.data?.length ? <tr><td colSpan={6} className="muted">Nenhum e-mail processado ainda.</td></tr> : logsReq.data.map(l => (
        <tr key={l.id}>
          <td>{fmtDateTime(l.created_at)}</td>
          <td><Badge tone="info">{l.source === 'webhook' ? 'Webhook' : 'IMAP'}</Badge></td>
          <td>{l.sender || '—'}</td>
          <td>{l.subject || '—'}</td>
          <td>{l.attachments_count} arquivo(s)</td>
          <td>
            {!l.nfe_results?.length ? <span className="muted">—</span> : l.nfe_results.map((r: any, idx: number) => (
              <div key={idx} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                <Badge tone={r.decision === 'LIBERAR' ? 'success' : 'danger'}>{r.decision === 'LIBERAR' ? 'LIBERAR' : `CORRIGIR (${r.errors_count})`}</Badge>
                <span style={{ fontSize: 12 }}>{r.filename}</span>
                {r.message && <button type="button" className="icon-button" title="Copiar mensagem pronta" onClick={() => { navigator.clipboard.writeText(r.message); setNotice('Mensagem copiada.') }}><Copy size={14} /></button>}
              </div>
            ))}
          </td>
        </tr>
      ))}
    </tbody></table></div>
  </>
}

function AlertsTab({ user }: { user: User }) {
  const cfgReq = useAsync<any>(() => api('/api/v1/alerts/config'))
  const logsReq = useAsync<any[]>(() => api('/api/v1/alerts/logs'))
  const [form, setForm] = useState<any>(null)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const canEdit = user.role === 'admin' && !user.is_demo

  const current = form ?? (cfgReq.data ? { ...cfgReq.data, whatsapp_token: '' } : null)
  if (!current) return <Loading />

  const setField = (k: string, v: any) => setForm({ ...current, [k]: v })

  async function save(e: FormEvent) {
    e.preventDefault(); setSaving(true); setError(''); setNotice('')
    try {
      const saved = await api<any>('/api/v1/alerts/config', { method: 'PUT', json: current })
      setForm({ ...saved, whatsapp_token: '' })
      cfgReq.reload()
      setNotice('Configuração de alertas salva com sucesso.')
    } catch (err: any) { setError(err.message) }
    finally { setSaving(false) }
  }

  async function sendTest() {
    setTesting(true); setError(''); setNotice('')
    try {
      const res = await api<{ sent: number; failed: number }>('/api/v1/alerts/test', { method: 'POST' })
      logsReq.reload()
      setNotice(`Teste concluído: ${res.sent} enviado(s), ${res.failed} falha(s). Veja o histórico abaixo.`)
    } catch (err: any) { setError(err.message) }
    finally { setTesting(false) }
  }

  const eventLabel: Record<string, string> = {
    nfe_divergence: 'Divergência de NF-e',
    process_overdue: 'Processo vencido',
    process_due_soon: 'Prazo próximo',
    pickup_overdue: 'Coleta atrasada',
    pickup_unconfirmed: 'Coleta sem confirmação',
    pickup_stalled: 'Coleta parada',
    test: 'Teste manual',
  }

  return <>
    <form className="settings-card" onSubmit={save}>
      <div className="module-title">
        <h3><Bell size={16} /> Alertas automáticos (E-mail e WhatsApp)</h3>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <Badge tone={current.enabled ? 'success' : 'warning'}>{current.enabled ? 'Ativos' : 'Desativados'}</Badge>
          <Badge tone={current.smtp_configured ? 'success' : 'warning'}>SMTP: {current.smtp_configured ? 'Configurado' : 'Pendente'}</Badge>
        </div>
      </div>
      <p className="page-description">Receba notificações automáticas sobre divergências de NF-e, prazos de processos e coletas atrasadas.</p>

      <label className="cookie-row" style={{ marginBottom: 12 }}>
        <div><strong>Ativar alertas automáticos para esta empresa</strong><span>Quando desligado, nenhum alerta automático será disparado.</span></div>
        <input type="checkbox" checked={Boolean(current.enabled)} onChange={e => setField('enabled', e.target.checked)} disabled={!canEdit} />
      </label>

      <h4 className="sub-title" style={{ marginTop: 8 }}>Canais de envio</h4>
      <label className="cookie-row" style={{ marginBottom: 8 }}>
        <div><strong>Alertas por E-mail (SMTP)</strong><span>Envia resumo formatado para os e-mails listados abaixo.</span></div>
        <input type="checkbox" checked={Boolean(current.email_enabled)} onChange={e => setField('email_enabled', e.target.checked)} disabled={!canEdit} />
      </label>
      <Field label="Destinatários de e-mail (separados por vírgula)">
        <input className="settings-input" value={current.email_recipients} onChange={e => setField('email_recipients', e.target.value)} placeholder="fiscal@empresa.com, operacoes@empresa.com" disabled={!canEdit} />
      </Field>

      <label className="cookie-row" style={{ marginTop: 12, marginBottom: 8 }}>
        <div><strong>Alertas por WhatsApp (Cloud API, Evolution API ou Webhook)</strong><span>Dispara mensagem automática com proteção contra SSRF em produção.</span></div>
        <input type="checkbox" checked={Boolean(current.whatsapp_enabled)} onChange={e => setField('whatsapp_enabled', e.target.checked)} disabled={!canEdit} />
      </label>

      <div className="form-row">
        <Field label="Provedor de WhatsApp">
          <select className="settings-input" value={current.whatsapp_provider} onChange={e => setField('whatsapp_provider', e.target.value)} disabled={!canEdit}>
            <option value="webhook">Webhook genérico (JSON)</option>
            <option value="whatsapp_cloud">WhatsApp Cloud API (Meta)</option>
            <option value="evolution">Evolution API</option>
          </select>
        </Field>
        <Field label="Número WhatsApp de destino (DDI + DDD)">
          <input className="settings-input" value={current.whatsapp_phone} onChange={e => setField('whatsapp_phone', e.target.value)} placeholder="5511999999999" disabled={!canEdit} />
        </Field>
      </div>
      <div className="form-row">
        <Field label={current.whatsapp_provider === 'whatsapp_cloud' ? 'URL customizada (opcional; padrão Meta Graph)' : 'URL do webhook / endpoint WhatsApp'}>
          <input className="settings-input" value={current.whatsapp_url} onChange={e => setField('whatsapp_url', e.target.value)} placeholder="https://api.seuprovedor.com/message/sendText" disabled={!canEdit} />
        </Field>
        {current.whatsapp_provider === 'whatsapp_cloud' ? (
          <Field label="Phone Number ID (Meta Cloud API)">
            <input className="settings-input" value={current.whatsapp_phone_number_id} onChange={e => setField('whatsapp_phone_number_id', e.target.value)} placeholder="123456789012345" disabled={!canEdit} />
          </Field>
        ) : (
          <Field label={current.has_whatsapp_token ? 'Token / API Key (já salvo — preencha para trocar)' : 'Token / API Key (opcional)'}>
            <input className="settings-input" type="password" value={current.whatsapp_token} onChange={e => setField('whatsapp_token', e.target.value)} placeholder="••••••••" disabled={!canEdit} />
          </Field>
        )}
      </div>
      {current.whatsapp_provider === 'whatsapp_cloud' && (
        <Field label={current.has_whatsapp_token ? 'Access Token Meta (já salvo — preencha para trocar)' : 'Access Token Meta'}>
          <input className="settings-input" type="password" value={current.whatsapp_token} onChange={e => setField('whatsapp_token', e.target.value)} placeholder="EAAG..." disabled={!canEdit} />
        </Field>
      )}

      <h4 className="sub-title" style={{ marginTop: 12 }}>Gatilhos automáticos</h4>
      <label className="cookie-row" style={{ marginBottom: 8 }}>
        <div><strong>Coletas atrasadas, sem confirmação ou paradas</strong><span>Avisa quando o prazo de retirada passa ou a coleta supera o prazo de acompanhamento sem protocolo ou avanço.</span></div>
        <input type="checkbox" checked={current.notify_pickup_overdue !== false} onChange={e => setField('notify_pickup_overdue', e.target.checked)} disabled={!canEdit} />
      </label>
      <Field label="Prazo de acompanhamento da transportadora (horas)">
        <input className="settings-input" type="number" min={1} max={720} value={current.pickup_sla_hours ?? 24}
          onChange={e => setField('pickup_sla_hours', Number(e.target.value))} disabled={!canEdit} style={{ maxWidth: 140 }} />
      </Field>
      <label className="cookie-row" style={{ marginBottom: 8 }}>
        <div><strong>NF-e com divergência ou erro</strong><span>Dispara na validação individual, em lote e na ingestão automática por e-mail.</span></div>
        <input type="checkbox" checked={Boolean(current.notify_nfe_divergence)} onChange={e => setField('notify_nfe_divergence', e.target.checked)} disabled={!canEdit} />
      </label>
      <label className="cookie-row" style={{ marginBottom: 8 }}>
        <div><strong>Processos vencidos</strong><span>Notifica uma única vez por processo/prazo quando o prazo já passou e o processo não foi concluído.</span></div>
        <input type="checkbox" checked={Boolean(current.notify_process_overdue)} onChange={e => setField('notify_process_overdue', e.target.checked)} disabled={!canEdit} />
      </label>
      <label className="cookie-row" style={{ marginBottom: 8 }}>
        <div><strong>Processos próximos do vencimento</strong><span>Notifica com antecedência sem duplicar o alerta para o mesmo prazo.</span></div>
        <input type="checkbox" checked={Boolean(current.notify_process_due_soon)} onChange={e => setField('notify_process_due_soon', e.target.checked)} disabled={!canEdit} />
      </label>
      <Field label="Avisar com quantos dias de antecedência (1 a 30)">
        <input className="settings-input" type="number" min={1} max={30} value={current.due_soon_days} onChange={e => setField('due_soon_days', Number(e.target.value) || 2)} disabled={!canEdit} style={{ maxWidth: 140 }} />
      </Field>

      {canEdit ? (
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
          <button className="primary-action" type="submit" disabled={saving}>{saving ? 'Salvando...' : 'Salvar alertas'}</button>
          <button className="secondary-action" type="button" onClick={sendTest} disabled={testing}><Send size={14} /> {testing ? 'Enviando teste...' : 'Testar alerta'}</button>
        </div>
      ) : (
        <p className="login-note">{user.is_demo ? 'Alteração e disparo de alertas desabilitados no modo demonstração.' : 'Somente administradores podem alterar a configuração de alertas.'}</p>
      )}
      <Alert>{error}</Alert><Alert kind="success">{notice}</Alert>
    </form>

    <h3 className="sub-title">Histórico de alertas</h3>
    <div className="table-card"><table><thead><tr><th>Quando</th><th>Evento</th><th>Canal</th><th>Destino</th><th>Situação</th><th>Detalhe</th></tr></thead><tbody>
      {!logsReq.data?.length ? <tr><td colSpan={6} className="muted">Nenhum alerta enviado ainda.</td></tr> : logsReq.data.map(l => (
        <tr key={l.id}>
          <td>{fmtDateTime(l.created_at)}</td>
          <td>{eventLabel[l.event_type] ?? l.event_type}</td>
          <td><Badge tone="info">{l.channel === 'whatsapp' ? 'WhatsApp' : 'E-mail'}</Badge></td>
          <td>{l.recipient || '—'}</td>
          <td><Badge tone={l.status === 'sent' ? 'success' : 'danger'}>{l.status === 'sent' ? 'Enviado' : 'Falhou'}</Badge></td>
          <td style={{ fontSize: 12 }}>{l.detail || '—'}</td>
        </tr>
      ))}
    </tbody></table></div>
  </>
}

export default function Settings({ user, branding, onBranding, initialTab, onModulesChanged }: { user: User; branding: Branding | null; onBranding: (b: Branding) => void; initialTab?: Tab; onModulesChanged?: () => void }) {
  const tabs: Tab[] = ['Identidade visual', 'Módulos', 'E-mail / Outlook', 'Alertas', 'Usuários', 'Plano', 'Minha conta', ...(user.role === 'admin' ? ['Auditoria' as Tab] : [])]
  const [tab, setTab] = useState<Tab>(initialTab ?? 'Identidade visual')
  return <section className="work-page wide">
    <div className="section-head"><div><h2>Configurações</h2><p>Marca, módulos, e-mail, alertas, equipe, plano e conta da empresa {user.company_name}.</p></div></div>
    <div className="tabs">{tabs.map(t => <button key={t} className={`tab ${tab === t ? 'active' : ''}`} onClick={() => setTab(t)}>{t}</button>)}</div>
    {tab === 'Identidade visual' && (branding ? <BrandingTab user={user} branding={branding} onSaved={onBranding} /> : <Loading />)}
    {tab === 'Módulos' && <ModulesTab user={user} onChanged={onModulesChanged} />}
    {tab === 'E-mail / Outlook' && <EmailInboxTab user={user} />}
    {tab === 'Alertas' && <AlertsTab user={user} />}
    {tab === 'Usuários' && <UsersTab user={user} />}
    {tab === 'Plano' && <PlanTab user={user} />}
    {tab === 'Minha conta' && <AccountTab user={user} />}
    {tab === 'Auditoria' && <AuditTab />}
  </section>
}
