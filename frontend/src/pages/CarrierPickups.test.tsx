import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import CarrierPickups from './CarrierPickups'
import PublicPickup from './PublicPickup'

const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })

afterEach(() => vi.restoreAllMocks())

it('shows pickups without confirmation and stalled pickups as distinct filterable exceptions', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async input => String(input).endsWith('/carriers') ? json([]) : json([
    { id: 1, status: 'requested', reference: 'NF 100', unconfirmed: true, stalled: false, tracking_protocol: 'COL-2026-000001', sla_hours: 24 },
    { id: 2, status: 'confirmed', reference: 'NF 200', unconfirmed: false, stalled: true, tracking_protocol: 'COL-2026-000002', sla_hours: 24 },
  ]))
  render(<CarrierPickups />)
  expect(await screen.findByText('NF 100')).toBeVisible()
  expect(screen.getByText('NF 200')).toBeVisible()
  await userEvent.selectOptions(screen.getByLabelText(/filtrar por situação/i), 'unconfirmed')
  expect(screen.getByText('NF 100')).toBeVisible()
  expect(screen.queryByText('NF 200')).not.toBeInTheDocument()
  await userEvent.selectOptions(screen.getByLabelText(/filtrar por situação/i), 'stalled')
  expect(screen.getByText('NF 200')).toBeVisible()
  expect(screen.queryByText('NF 100')).not.toBeInTheDocument()
})

it('keeps issuer tracking read-only and lets the carrier register its protocol separately', async () => {
  const publicData = { tracking_protocol: 'COL-2026-000001', status: 'Solicitada', history: [] }
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (String(input).endsWith('/track')) return json(publicData)
    if (String(input).endsWith('/update')) return json({ ...publicData, status: 'Confirmada' })
    return json({ ...publicData, carrier_protocol: '', update_options: [{ label: 'Confirmada', value: 'confirmed' }] })
  })
  const { unmount } = render(<PublicPickup token="tracking-link-demo" carrier={false} />)
  expect(await screen.findByText('COL-2026-000001')).toBeVisible()
  expect(screen.queryByLabelText(/protocolo da transportadora/i)).not.toBeInTheDocument()
  unmount()
  render(<PublicPickup token="carrier-link-demo" carrier />)
  await userEvent.type(await screen.findByLabelText(/protocolo da transportadora/i), 'TR-12')
  await userEvent.click(screen.getByRole('button', { name: 'Salvar atualização' }))
  expect(await screen.findByText('Coleta atualizada.')).toBeVisible()
  expect(fetch).toHaveBeenCalledWith('/api/v1/public/pickups/carrier/update', expect.objectContaining({
    method: 'POST', body: JSON.stringify({ token: 'carrier-link-demo', protocol: 'TR-12', status: 'confirmed' }),
  }))
})
