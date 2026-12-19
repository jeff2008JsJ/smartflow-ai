import React, { useEffect, useState } from 'react'
import { Truck } from 'lucide-react'
import { api, fmtDate, fmtDateTime } from '../api'
import { Alert, Badge, Field, Loading, PageHead, useAsync } from '../ui'

type PublicData = {
  tracking_protocol: string
  status: string
  requested_on: string
  expected_on: string | null
  collected_on: string | null
  history: { status: string; created_at: string }[]
  carrier_protocol?: string
  update_options?: { label: string; value: string }[]
  can_attach_proof?: boolean
}

const PATH = '/api/v1/public/pickups'

export default function PublicPickup({ token, carrier }: { token: string; carrier: boolean }) {
  const pickup = useAsync<PublicData>(() => api(`${PATH}/${carrier ? 'carrier' : 'track'}`, { method: 'POST', json: { token } }), [token, carrier])
  const [draft, setDraft] = useState<{ protocol: string; status: string }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const data = pickup.data
  const reload = pickup.reload
  useEffect(() => {
    if (carrier) return
    const handle = window.setInterval(reload, 15000)
    return () => window.clearInterval(handle)
  }, [carrier, reload])
  const form = draft ?? { protocol: data?.carrier_protocol ?? '', status: data?.update_options?.[0]?.value ?? '' }
  async function submit(action: () => Promise<PublicData>, success: string) {
    setBusy(true); setError(''); setNotice('')
    try { pickup.setData(await action()); setDraft(undefined); setNotice(success) }
    catch (err: any) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <main className="work-page wide" style={{ maxWidth: 760, margin: '40px auto', padding: '0 16px' }}>
    <PageHead title={carrier ? 'Atualizar coleta' : 'Acompanhar coleta'} subtitle={carrier ? 'Acesso privado da transportadora' : 'Acompanhamento de retirada e transporte'}>
      <button className="secondary-action" type="button" disabled={busy || pickup.loading} onClick={reload}>Atualizar página</button>
    </PageHead>
    <Alert>{pickup.error || error}</Alert><Alert kind="success">{notice}</Alert>
    {pickup.loading && !data ? <Loading /> : data && !pickup.error && <div className="settings-card" style={{ maxWidth: 'none' }}>
      <div className="module-title"><h3><Truck size={17} /> {data.tracking_protocol}</h3><Badge tone="info">{data.status}</Badge></div>
      <p>Solicitada: {fmtDate(data.requested_on)} · Prevista: {fmtDate(data.expected_on)} · Coletada: {fmtDate(data.collected_on)}</p>
      {carrier && !!data.update_options?.length && <form onSubmit={event => {
        event.preventDefault()
        submit(() => api(`${PATH}/carrier/update`, { method: 'POST', json: { token, ...form } }), 'Coleta atualizada.')
      }}>
        <Field label="Protocolo da transportadora"><input className="settings-input" value={form.protocol} maxLength={120}
          onChange={event => setDraft({ ...form, protocol: event.target.value })} /></Field>
        <Field label="Situação"><select className="settings-input" value={form.status} onChange={event => setDraft({ ...form, status: event.target.value })}>
          {data.update_options.map(option => <option value={option.value} key={option.value}>{option.label}</option>)}
        </select></Field>
        <button className="primary-action" disabled={busy}>Salvar atualização</button>
      </form>}
      {carrier && data.can_attach_proof && <Field label="Anexar comprovante (PDF ou imagem)">
        <input className="settings-input" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" disabled={busy} onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (!file) return
          const body = new FormData()
          body.append('token', token); body.append('file', file)
          submit(() => api(`${PATH}/carrier/proof`, { method: 'POST', body }), 'Comprovante enviado.')
        }} />
      </Field>}
      <h4 className="sub-title">Histórico de acompanhamento</h4>
      <ul>{data.history.map((entry, index) => <li key={`${entry.created_at}-${index}`}>{fmtDateTime(entry.created_at)} · {entry.status}</li>)}</ul>
    </div>}
  </main>
}
