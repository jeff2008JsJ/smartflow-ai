import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import NfeValidator from './NfeValidator'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('NfeValidator batch mode and Excel/CSV export', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('authorizes a saved validation and shows its new send history', async () => {
    const user = userEvent.setup()
    const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 2, filename: 'NF-exemplo.xml', created_at: '2026-12-19T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/2')) return jsonResponse({
        validation_id: 2, decision: 'LIBERAR', errors_count: 0, warnings_count: 0, summary: { nf_number: '0002' },
        checks: [], items_comparison: [], reply_status: 'pending', replies: [],
      })
      if (path.endsWith('/reply/approval')) return jsonResponse({
        reply_status: 'released', reply: { id: 1, delivery: 'sent', recipients: ['fiscal@example.com'],
          subject: 'Emissão autorizada', created_at: '2026-12-19T10:10:00Z' },
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '2')
    await user.click(await screen.findByRole('button', { name: 'Autorizar emissão na SEFAZ' }))
    expect(await screen.findByText('Liberada')).toBeVisible()
    expect(screen.getByText('Enviado via SMTP')).toBeVisible()
    expect(fetch).toHaveBeenCalledWith('/api/v1/nfe/validations/2/reply/approval', expect.objectContaining({ method: 'POST' }))
  })

  it('validates multiple NF-e documents in batch and triggers Excel/CSV export', async () => {
    const user = userEvent.setup()
    const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock')
    const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.endsWith('/api/v1/documents')) {
        return Promise.resolve(jsonResponse([
          { id: 1, original_name: 'NF-000438.xml', created_at: '2026-12-10T10:00:00Z' },
          { id: 2, original_name: 'NF-000439.xml', created_at: '2026-12-11T10:00:00Z' },
        ]))
      }
      if (url.endsWith('/api/v1/company/modules')) {
        return Promise.resolve(jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: { partner_label: 'fornecedor' } }))
      }
      if (url.endsWith('/api/v1/nfe/validate-batch')) {
        return Promise.resolve(jsonResponse({
          summary: { total: 2, approved: 1, needs_correction: 1, failed: 0, total_invoice_value: 2150 },
          items: [
            {
              document_id: 1,
              document_name: 'NF-000438.xml',
              decision: 'LIBERAR',
              status_label: 'Liberar',
              nf_number: '000438',
              series: '1',
              issue_date: '2026-12-10',
              emitter_name: 'Aurora Ficticia',
              emitter_cnpj: '22.333.444/0001-55',
              emitter_uf: 'SP',
              products_total: 1000,
              ipi_total: 150,
              icms_total: 180,
              invoice_total: 1150,
              errors_count: 0,
              warnings_count: 0,
              divergences: [],
              error_detail: '',
              result: null,
            },
            {
              document_id: 2,
              document_name: 'NF-000439.xml',
              decision: 'CORRIGIR_STA',
              status_label: 'Corrigir',
              nf_number: '000439',
              series: '1',
              issue_date: '2026-12-11',
              emitter_name: 'Norte Ficticia',
              emitter_cnpj: '44.555.666/0001-77',
              emitter_uf: 'SP',
              products_total: 1000,
              ipi_total: 0,
              icms_total: 180,
              invoice_total: 1000,
              errors_count: 2,
              warnings_count: 0,
              divergences: ['NCM dos itens: NCM fora da lista', 'Frete (FOB): Frete não é FOB'],
              error_detail: '',
              result: null,
            },
          ],
        }))
      }
      if (url.endsWith('/api/v1/nfe/export-batch')) {
        return Promise.resolve(new Response(new Blob(['ok']), { status: 200 }))
      }
      return Promise.resolve(jsonResponse({}))
    })

    render(<NfeValidator />)
    await user.click(await screen.findByRole('tab', { name: /validação em lote/i }))
    await user.click(await screen.findByRole('button', { name: /selecionar todas \(2\)/i }))
    await user.click(screen.getByRole('button', { name: /validar lote \(2\)/i }))

    expect(await screen.findByText('Aurora Ficticia')).toBeInTheDocument()
    expect(screen.getByText('Norte Ficticia')).toBeInTheDocument()
    expect(screen.getByText(/NCM dos itens: NCM fora da lista/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /exportar excel/i }))
    await user.click(screen.getByRole('button', { name: /exportar csv/i }))

    await waitFor(() => {
      const exportCalls = fetchMock.mock.calls.filter(([u]) => String(u).endsWith('/api/v1/nfe/export-batch'))
      expect(exportCalls).toHaveLength(2)
    })
    expect(createUrl).toHaveBeenCalledTimes(2)
    expect(revokeUrl).toHaveBeenCalledTimes(2)
  })
})
