import React, { FormEvent, useState } from 'react'
import { Download, Plus, Trash2, Truck } from 'lucide-react'
import { api, download, fmtDate, fmtDateTime, upload } from '../api'
import { Alert, Badge, CleanupActions, Field, Loading, Modal, PageHead, useAsync } from '../ui'

const PATH = '/api/v1/pickups'
const STATUS = { draft: 'Rascunho', requested: 'Solicitada', confirmed: 'Confirmada', collected: 'Coletada',
  in_transit: 'Em trânsito', delivered: 'Entregue', overdue: 'Atrasada', cancelled: 'Cancelada' }
type Status = keyof typeof STATUS
type CarrierDraft = { name: string; cnpj: string; contact: string; email: string; phone: string }
type Carrier = CarrierDraft & { id: number }
type PickupDraft = { carrier_id: number | null; reference: string; origin: string; destination: string; volumes: number | null;
  weight_kg: number | null; requested_on: string; expected_on: string | null; protocol: string; notes: string; status: Status }
type Pickup = PickupDraft & { id: number; validation_id: number | null; tracking_protocol: string; overdue: boolean; days_late: number; collected_on: string | null;
  unconfirmed: boolean; stalled: boolean; sla_hours: number; status_changed_at: string }
type Event = { id: number; kind: string; detail: string; proof_name: string; created_at: string }
type Links = { tracking_token: string | null; carrier_token: string | null }
const NEW_CARRIER: CarrierDraft = { name: '', cnpj: '', contact: '', email: '', phone: '' }
const waiting = (status: Status) => ['requested', 'confirmed', 'overdue'].includes(status)
const newPickup = (): PickupDraft => ({ carrier_id: null, reference: '', origin: '', destination: '', volumes: null, weight_kg: null,
  requested_on: new Date().toLocaleDateString('en-CA'), expected_on: null, protocol: '', notes: '', status: 'requested' })

function PickupHistory({ pickup, carrier }: { pickup: Pickup; carrier?: Carrier }) {
  const url = `${PATH}/${pickup.id}`
  const history = useAsync<Event[]>(() => api(`${url}/history`), [url])
  const links = useAsync<Links>(() => api(`${url}/links`), [url])
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [mailto, setMailto] = useState('')
  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('')
    try { await action() } catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <div className="settings-card" style={{ maxWidth: 'none', marginTop: 16 }}>
    <div className="module-title"><h3>Histórico · {pickup.reference}</h3><Badge tone="info">{pickup.tracking_protocol}</Badge></div>
    <h4 className="sub-title">Links de acompanhamento</h4>
    <p className="muted">Compartilhe o link de leitura com o emissor. Envie o link privado de atualização apenas à transportadora.</p>
    {links.data && (['tracking', 'carrier'] as const).map(kind => {
      const caption = kind === 'tracking' ? 'Rastreamento (somente leitura)' : 'Atualização (uso da transportadora)'
      const linkToken = links.data?.[`${kind}_token`]
      const value = linkToken ? `${window.location.origin}${window.location.pathname}#${kind === 'tracking' ? 'coleta' : 'atualizar-coleta'}=${linkToken}` : ''
      const change = (action: 'regenerate' | 'revoke') => run(async () => {
        links.setData(await api<Links>(`${url}/links/${kind}/${action}`, { method: 'POST' }))
        await history.reload()
      })
      return <div key={kind} style={{ marginBottom: 12 }}>
        <Field label={caption}><input className="settings-input" readOnly value={value} placeholder="Link desativado" onFocus={e => e.target.select()} /></Field>
        <div className="row-actions" style={{ flexWrap: 'wrap' }}>
          {value && <button type="button" className="secondary-action" disabled={busy} onClick={() => run(async () => {
            await navigator.clipboard.writeText(value); setNotice('Link copiado.')
          })}>Copiar link</button>}
          {value && <button type="button" className="secondary-action" disabled={busy} onClick={() => change('revoke')}>Revogar</button>}
          <button type="button" className="secondary-action" disabled={busy} onClick={() => change('regenerate')}>{value ? 'Gerar novo link' : 'Gerar link'}</button>
        </div>
      </div>
    })}
    <form onSubmit={event => {
      event.preventDefault()
      run(async () => { await api(`${url}/followups`, { method: 'POST', json: { detail: note } }); setNote(''); await history.reload() })
    }}>
      <Field label="Acompanhamento"><textarea className="settings-input" rows={2} required maxLength={2000} value={note} onChange={e => setNote(e.target.value)} /></Field>
      <button className="primary-action" disabled={busy || !note.trim()}>Registrar acompanhamento</button>
    </form>
    <div className="row-actions" style={{ marginTop: 12, flexWrap: 'wrap' }}>
      <Field label="Anexar comprovante (PDF ou imagem)"><input className="settings-input" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" disabled={busy}
        onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (file) run(async () => { await upload(`${url}/proofs`, file); await history.reload() })
        }} /></Field>
      {(waiting(pickup.status) || pickup.status === 'collected' || pickup.status === 'in_transit') && carrier?.email && <button type="button" className="secondary-action" disabled={busy}
        onClick={() => run(async () => {
          setMailto('')
          const response = await api<{ delivery: string; mailto: string | null }>(`${url}/reminder`, { method: 'POST' })
          setMailto(response.mailto ?? '')
          if (response.delivery === 'sent') setNotice('Cobrança enviada por e-mail.')
          if (response.delivery === 'partial') setNotice('Cobrança enviada a parte dos destinatários.')
          await history.reload()
        })}>Cobrar transportadora</button>}
      {mailto && <a className="secondary-action" href={mailto}>Abrir no aplicativo de e-mail</a>}
    </div>
    <Alert>{error || history.error || links.error}</Alert><Alert kind="success">{notice}</Alert>
    {history.loading && !history.data ? <Loading /> : <ul>
      {history.data?.map(row => <li key={row.id}>
        <strong>{fmtDateTime(row.created_at)}</strong> · {row.detail}{' '}
        {row.proof_name && <button type="button" className="secondary-action" disabled={busy}
          onClick={() => run(() => download(`${url}/proofs/${row.id}`, row.proof_name))}>{row.proof_name}</button>}
      </li>)}
    </ul>}
  </div>
}

export default function CarrierPickups({ initialPickupId, isAdmin }: { initialPickupId?: number; isAdmin?: boolean }) {
  const carriers = useAsync<Carrier[]>(() => api(`${PATH}/carriers`))
  const pickups = useAsync<Pickup[]>(() => api(PATH))
  const [carrierEdit, setCarrierEdit] = useState<(CarrierDraft & { id?: number }) | null>(null)
  const [pickupEdit, setPickupEdit] = useState<(PickupDraft & { id?: number }) | null>(null)
  const [selectedId, setSelectedId] = useState(initialPickupId)
  const [historyVersion, setHistoryVersion] = useState(0)
  const [status, setStatus] = useState<Status | 'unconfirmed' | 'stalled' | ''>('')
  const [carrierFilter, setCarrierFilter] = useState('')
  const [search, setSearch] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const working = saving || exporting || deleting
  const carrierOptions = carriers.data?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)
  const rows = pickups.data ?? []
  const selected = rows.find(row => row.id === selectedId)
  const carrierName = (id: number | null) => carriers.data?.find(row => row.id === id)?.name ?? '—'
  const visible = rows.filter(row => {
    const visibleStatus = row.overdue ? 'overdue' : row.status
    const statusMatches = status === 'unconfirmed' ? row.unconfirmed : status === 'stalled' ? row.stalled : !status || status === visibleStatus
    return statusMatches && (!carrierFilter || carrierFilter === String(row.carrier_id))
      && `${row.reference} ${row.tracking_protocol} ${row.protocol} ${row.origin} ${row.destination}`.toLowerCase().includes(search.trim().toLowerCase())
  })

  async function saveCarrier(event: FormEvent) {
    event.preventDefault()
    if (!carrierEdit) return
    setSaving(true); setError('')
    try {
      const { id, ...json } = carrierEdit
      await api(id ? `${PATH}/carriers/${id}` : `${PATH}/carriers`, { method: id ? 'PUT' : 'POST', json })
      await carriers.reload(); setCarrierEdit(null)
    } catch (err: any) { setError(err.message) }
    finally { setSaving(false) }
  }

  async function savePickup(event: FormEvent) {
    event.preventDefault()
    if (!pickupEdit) return
    setSaving(true); setError('')
    try {
      const { id, ...json } = pickupEdit
      const row = await api<Pickup>(id ? `${PATH}/${id}` : PATH, { method: id ? 'PUT' : 'POST', json })
      await pickups.reload(); setSelectedId(row.id); setHistoryVersion(version => version + 1); setPickupEdit(null)
    } catch (err: any) { setError(err.message) }
    finally { setSaving(false) }
  }

  async function exportReport(format: 'xlsx' | 'csv') {
    setExporting(true); setError('')
    try { await download(`${PATH}/report/${format}`, `atrasos-transportadoras.${format}`) }
    catch (err: any) { setError(err.message) }
    finally { setExporting(false) }
  }

  function clearScreen() {
    setCarrierEdit(null); setPickupEdit(null); setSelectedId(undefined)
    setStatus(''); setCarrierFilter(''); setSearch(''); setError('')
  }

  async function remove(path: string, prompt: string, afterDelete: () => void, reloadCarriers = false) {
    if (!confirm(prompt)) return
    setDeleting(true); setError('')
    try {
      await api(path, { method: 'DELETE' })
      afterDelete()
      await Promise.all([pickups.reload(), reloadCarriers && carriers.reload()])
    } catch (err: any) { setError(err.message) }
    finally { setDeleting(false) }
  }

  const counts = [
    ['Aguardando coleta', rows.filter(row => waiting(row.status)).length],
    ['Atrasadas', rows.filter(row => row.overdue).length],
    ['Sem confirmação', rows.filter(row => row.unconfirmed).length],
    ['Paradas', rows.filter(row => row.stalled).length],
    ['Em trânsito', rows.filter(row => row.status === 'in_transit').length],
    ['Entregues', rows.filter(row => row.status === 'delivered').length],
  ] as const

  return <section className="work-page wide">
    <PageHead title="Coletas e Transportadoras" subtitle="Acompanhe solicitações, prazos, protocolos e comprovantes de retirada.">
      <button className="primary-action" type="button" disabled={working} onClick={() => { setError(''); setPickupEdit(newPickup()) }}><Plus size={16} /> Nova coleta</button>
      <button className="secondary-action" type="button" disabled={working} onClick={() => { setError(''); setCarrierEdit(NEW_CARRIER) }}><Truck size={16} /> Nova transportadora</button>
      <CleanupActions clearScreen={clearScreen} disabled={working} clearHistory={isAdmin ? () => remove(
        `${PATH}/history`, 'Excluir todas as coletas da empresa, incluindo seus históricos e comprovantes? O cadastro de transportadoras será mantido. Esta ação não pode ser desfeita.', clearScreen
      ) : undefined} />
    </PageHead>
    <section className="metrics">{counts.map(([label, count]) => <div key={label} className="metric"><span>{label}</span><strong>{pickups.data ? count : '—'}</strong></div>)}</section>
    <div className="settings-card" style={{ maxWidth: 'none', marginBottom: 16 }}>
      <div className="form-row">
        <Field label="Buscar coleta"><input className="settings-input" value={search} onChange={e => setSearch(e.target.value)} placeholder="NF-e, pedido ou protocolo" /></Field>
        <Field label="Filtrar por situação"><select className="settings-input" value={status} onChange={e => setStatus(e.target.value as typeof status)}>
          <option value="">Todas</option>{Object.entries(STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          <option value="unconfirmed">Sem confirmação</option><option value="stalled">Parada</option>
        </select></Field>
        <Field label="Filtrar por transportadora"><select className="settings-input" value={carrierFilter} onChange={e => setCarrierFilter(e.target.value)}>
          <option value="">Todas</option>{carrierOptions}
        </select></Field>
      </div>
      <div className="row-actions" style={{ flexWrap: 'wrap' }}>
        <button className="secondary-action" type="button" disabled={exporting} onClick={() => exportReport('xlsx')}><Download size={15} /> Relatório de atrasos (Excel)</button>
        <button className="secondary-action" type="button" disabled={exporting} onClick={() => exportReport('csv')}><Download size={15} /> Relatório de atrasos (CSV)</button>
      </div>
    </div>
    <Alert>{pickups.error || carriers.error || (!carrierEdit && !pickupEdit ? error : '')}</Alert>
    {!pickups.data ? <Loading /> : !visible.length ? <p className="muted">Nenhuma coleta encontrada.</p> : <div className="table-card"><table>
      <thead><tr><th>NF-e / Pedido</th><th>Transportadora</th><th>Origem → destino</th><th>Solicitada em</th><th>Prevista para</th><th>Situação</th><th>Protocolo</th><th>Ações</th></tr></thead>
      <tbody>{visible.map(row => <tr key={row.id}>
        <td><strong>{row.reference}</strong></td><td>{carrierName(row.carrier_id)}</td><td>{row.origin || '—'} → {row.destination || '—'}</td>
        <td>{fmtDate(row.requested_on)}</td><td>{fmtDate(row.expected_on)}</td>
        <td>
          <Badge tone={row.overdue ? 'danger' : row.status === 'delivered' ? 'success' : 'neutral'}>{row.overdue ? `Atrasada · ${row.days_late} dia(s)` : STATUS[row.status]}</Badge>
          {row.unconfirmed && <Badge tone="warning">Sem confirmação</Badge>}
          {row.stalled && <Badge tone="warning">Parada</Badge>}
          {(row.unconfirmed || row.stalled) && <small className="muted block">Prazo de acompanhamento: {row.sla_hours} h</small>}
        </td>
        <td><strong>{row.tracking_protocol}</strong>{row.protocol && <small className="muted block">Transportadora: {row.protocol}</small>}</td>
        <td><div className="row-actions"><button type="button" className="secondary-action" onClick={() => setSelectedId(row.id)}>Histórico</button>
          <button type="button" className="secondary-action" disabled={working} onClick={() => { setError(''); setPickupEdit(row) }}>Editar coleta</button>
          <button type="button" className="icon-button danger" title="Excluir coleta" aria-label="Excluir coleta" disabled={working}
            onClick={() => remove(`${PATH}/${row.id}`, `Excluir a coleta "${row.reference}" e seus comprovantes?`, () => setSelectedId(id => id === row.id ? undefined : id))}><Trash2 size={16} /></button></div></td>
      </tr>)}</tbody>
    </table></div>}
    {selected && <PickupHistory key={`${selected.id}-${historyVersion}`} pickup={selected} carrier={carriers.data?.find(row => row.id === selected.carrier_id)} />}
    <h3 className="sub-title" style={{ marginTop: 20 }}>Transportadoras cadastradas</h3>
    {carriers.data?.length ? <div className="table-card"><table>
      <thead><tr><th>Nome</th><th>CNPJ</th><th>Contato</th><th>E-mail</th><th>Telefone</th><th>Ações</th></tr></thead>
      <tbody>{carriers.data.map(row => <tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.cnpj || '—'}</td>
        <td>{row.contact || '—'}</td><td>{row.email || '—'}</td><td>{row.phone || '—'}</td>
        <td><div className="row-actions"><button type="button" className="secondary-action" disabled={working} onClick={() => { setError(''); setCarrierEdit(row) }}>Editar transportadora</button>
          <button type="button" className="icon-button danger" title="Excluir transportadora" aria-label="Excluir transportadora" disabled={working}
            onClick={() => remove(`${PATH}/carriers/${row.id}`, `Excluir a transportadora "${row.name}"? Suas coletas não serão excluídas.`, () => {
              setCarrierFilter(filter => filter === String(row.id) ? '' : filter)
              if (selected?.carrier_id === row.id) setHistoryVersion(version => version + 1)
            }, true)}><Trash2 size={16} /></button></div></td></tr>)}</tbody>
    </table></div> : <p className="muted">Nenhuma transportadora cadastrada.</p>}
    {carrierEdit && <Modal title={carrierEdit.id ? 'Editar transportadora' : 'Nova transportadora'} onClose={() => setCarrierEdit(null)}>
      <form className="form-grid" onSubmit={saveCarrier}>
        {([['name', 'Nome', 180], ['cnpj', 'CNPJ', 20], ['contact', 'Pessoa de contato', 120], ['email', 'E-mails (separados por vírgula)', 254], ['phone', 'Telefone', 40]] as const).map(([key, label, limit]) =>
          <Field key={key} label={label}><input className="settings-input" type={key === 'email' ? 'email' : key === 'phone' ? 'tel' : 'text'}
            required={key === 'name'} multiple={key === 'email'} maxLength={limit} value={carrierEdit[key]} onChange={e => setCarrierEdit({ ...carrierEdit, [key]: e.target.value })} /></Field>)}
        <Alert>{error}</Alert><div className="modal-actions"><button type="button" className="secondary-action" disabled={working} onClick={clearScreen}>Limpar tela</button><button className="primary-action" disabled={working}>Salvar transportadora</button></div>
      </form>
    </Modal>}
    {pickupEdit && <Modal title={pickupEdit.id ? 'Editar coleta' : 'Nova coleta'} onClose={() => setPickupEdit(null)}>
      <form className="form-grid" onSubmit={savePickup}>
        <Field label="NF-e(s) ou pedido"><input className="settings-input" required maxLength={240} value={pickupEdit.reference} onChange={e => setPickupEdit({ ...pickupEdit, reference: e.target.value })} /></Field>
        <div className="form-row">
          <Field label="Transportadora"><select className="settings-input"
            required={!['draft', 'cancelled'].includes(pickupEdit.status) && (!pickupEdit.id ||
              rows.some(row => row.id === pickupEdit.id && (row.carrier_id !== null || row.status === 'draft')))}
            value={pickupEdit.carrier_id ?? ''}
            onChange={e => setPickupEdit({ ...pickupEdit, carrier_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Selecione...</option>{carrierOptions}
          </select></Field>
          <Field label="Situação"><select className="settings-input" value={pickupEdit.status} onChange={e => setPickupEdit({ ...pickupEdit, status: e.target.value as Status })}>
            {Object.entries(STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></Field>
        </div>
        <div className="form-row">{([['origin', 'Origem'], ['destination', 'Destino']] as const).map(([key, label]) =>
          <Field key={key} label={label}><input className="settings-input" maxLength={240} value={pickupEdit[key]} onChange={e => setPickupEdit({ ...pickupEdit, [key]: e.target.value })} /></Field>)}</div>
        <div className="form-row">{([['volumes', 'Volumes', 1], ['weight_kg', 'Peso bruto (kg)', 'any']] as const).map(([key, label, step]) =>
          <Field key={key} label={label}><input className="settings-input" type="number" min={0} step={step} max={1e9} value={pickupEdit[key] ?? ''}
            onChange={e => setPickupEdit({ ...pickupEdit, [key]: e.target.value === '' ? null : e.target.valueAsNumber })} /></Field>)}</div>
        <div className="form-row">
          <Field label="Data solicitada"><input className="settings-input" required type="date" value={pickupEdit.requested_on} onChange={e => setPickupEdit({ ...pickupEdit, requested_on: e.target.value })} /></Field>
          <Field label="Data prevista"><input className="settings-input" required={!['draft', 'cancelled'].includes(pickupEdit.status)} type="date" min={pickupEdit.requested_on} value={pickupEdit.expected_on ?? ''}
            onChange={e => setPickupEdit({ ...pickupEdit, expected_on: e.target.value || null })} /></Field>
        </div>
        <Field label="Protocolo da transportadora"><input className="settings-input" maxLength={120} value={pickupEdit.protocol} onChange={e => setPickupEdit({ ...pickupEdit, protocol: e.target.value })} /></Field>
        <Field label="Observações"><textarea className="settings-input" rows={2} maxLength={4000} value={pickupEdit.notes} onChange={e => setPickupEdit({ ...pickupEdit, notes: e.target.value })} /></Field>
        <Alert>{error}</Alert><div className="modal-actions"><button type="button" className="secondary-action" disabled={working} onClick={clearScreen}>Limpar tela</button><button className="primary-action" disabled={working}>Salvar coleta</button></div>
      </form>
    </Modal>}
  </section>
}
