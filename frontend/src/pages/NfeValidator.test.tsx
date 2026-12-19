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
    vi.unstubAllGlobals()
  })

  it('resets a displayed validation without deleting it and confirms deletion separately', async () => {
    const user = userEvent.setup()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    let saved = true
    const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const path = String(input)
      if (path.endsWith('/company/modules')) return jsonResponse({ nfe_config: { recipient_cnpj: '123' } })
      if (path.endsWith('/validations')) return jsonResponse(saved ? [
        { id: 2, filename: 'NF-exemplo.xml', created_at: '2026-12-19T10:00:00Z', status: 'pending' },
      ] : [])
      if (path.endsWith('/validations/2') && init?.method === 'DELETE') {
        saved = false
        return new Response(null, { status: 204 })
      }
      if (path.endsWith('/validations/2')) return jsonResponse({
        validation_id: 2, decision: 'LIBERAR', errors_count: 0, warnings_count: 0, summary: { nf_number: '0002' },
        checks: [], items_comparison: [], reply_status: 'pending', replies: [],
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    expect(screen.queryByRole('button', { name: 'Limpar histórico' })).not.toBeInTheDocument()
    const recent = await screen.findByLabelText('Validações recentes')
    await user.selectOptions(recent, '2')
    expect(await screen.findByRole('button', { name: 'Excluir validação' })).toBeVisible()
    const cnpj = screen.getByPlaceholderText('Vazio = valida qualquer CNPJ válido')
    await user.type(cnpj, '999')
    await user.click(screen.getByRole('button', { name: 'Limpar tela' }))
    expect(cnpj).toHaveValue('123')
    expect(recent).toHaveValue('')
    expect(screen.queryByRole('button', { name: 'Excluir validação' })).not.toBeInTheDocument()
    expect(confirm).not.toHaveBeenCalled()
    await user.selectOptions(recent, '2')
    const remove = await screen.findByRole('button', { name: 'Excluir validação' })
    await user.click(remove)
    expect(fetch).not.toHaveBeenCalledWith('/api/v1/nfe/validations/2', expect.objectContaining({ method: 'DELETE' }))
    await user.click(remove)
    await waitFor(() => expect(screen.queryByLabelText('Validações recentes')).not.toBeInTheDocument())
    expect(fetch).toHaveBeenCalledWith('/api/v1/nfe/validations/2', expect.objectContaining({ method: 'DELETE' }))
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
      if (path.endsWith('/reply/approval/preview')) return jsonResponse({
        subject: 'Autorização de emissão — NF-e 0002', text_body: 'Pode emitir na SEFAZ.',
        html_body: '<p>Pode emitir na SEFAZ.</p>', mailto: 'mailto:fiscal@example.com?subject=Autoriza%C3%A7%C3%A3o',
      })
      if (path.endsWith('/reply/approval')) return jsonResponse({
        reply_status: 'released', reply: { id: 1, delivery: 'sent', recipients: ['fiscal@example.com'],
          subject: 'Emissão autorizada', created_at: '2026-12-19T10:10:00Z' },
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '2')
    await user.click(await screen.findByRole('button', { name: 'Prévia do e-mail' }))
    expect(await screen.findByTitle('Prévia do e-mail de autorização de emissão')).toHaveAttribute('srcdoc', '<p>Pode emitir na SEFAZ.</p>')
    expect(screen.getByRole('link', { name: 'Abrir no aplicativo de e-mail' })).toHaveAttribute('href', expect.stringContaining('mailto:fiscal@example.com'))
    await user.click(await screen.findByRole('button', { name: 'Autorizar emissão na SEFAZ' }))
    expect(await screen.findByText('Liberada')).toBeVisible()
    expect(screen.getByText('Enviado via SMTP')).toBeVisible()
    expect(fetch).toHaveBeenCalledWith('/api/v1/nfe/validations/2/reply/approval', expect.objectContaining({ method: 'POST' }))
  })

  it('warns that the NF-e was already issued and sends pickup email to the selected carrier', async () => {
    const user = userEvent.setup()
    const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true, carrier_pickups: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 2, filename: 'NF-exemplo.xml', created_at: '2026-12-19T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/2')) return jsonResponse({
        validation_id: 2, decision: 'LIBERAR', errors_count: 0, warnings_count: 0,
        summary: { nf_number: '0002', sefaz_protocol: { number: '135260000000001', received_at: '2026-12-10T10:16:00-03:00' } },
        checks: [], items_comparison: [], reply_status: 'pending', replies: [],
      })
      if (path.endsWith('/email-carriers')) return jsonResponse({
        carriers: [{ id: 11, name: 'Transportadora Padrão', email: 'padrao@example.com' },
          { id: 12, name: 'Transportadora Alternativa', email: 'agenda@example.com' }], default_carrier_id: 11,
      })
      if (path.endsWith('/email/12/preview')) return jsonResponse({
        subject: 'Coleta da NF-e 0002', text_body: 'Agende a coleta.', html_body: '<p>Agende a coleta.</p>',
        mailto: 'mailto:agenda@example.com?subject=Coleta',
      })
      if (path.endsWith('/email/12')) return jsonResponse({ delivery: 'sent', mailto: null })
      return jsonResponse([])
    })
    render(<NfeValidator onPickupCreated={vi.fn()} />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '2')
    expect(await screen.findByText('NF-e já emitida na SEFAZ')).toBeVisible()
    expect(screen.getByText('135260000000001')).toBeVisible()
    expect(screen.getByText(/Recebido em/)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Autorizar emissão na SEFAZ' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Copiar mensagem' })).not.toBeInTheDocument()

    const select = await screen.findByLabelText('Transportadora para coleta')
    await waitFor(() => expect(select).toHaveValue('11'))
    await user.selectOptions(select, '12')
    expect(screen.getByText('Para: agenda@example.com')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Prévia do e-mail de coleta' }))
    expect(await screen.findByTitle('Prévia do e-mail de coleta')).toHaveAttribute('srcdoc', '<p>Agende a coleta.</p>')
    expect(screen.getByRole('link', { name: 'Abrir e-mail de coleta no aplicativo' })).toHaveAttribute('href', 'mailto:agenda@example.com?subject=Coleta')
    await user.click(screen.getByRole('button', { name: 'Enviar e-mail de coleta' }))
    expect(await screen.findByText('Enviado via SMTP')).toBeVisible()
    expect(fetch).toHaveBeenCalledWith('/api/v1/pickups/from-nfe/2/email/12', expect.objectContaining({ method: 'POST' }))
  })

  it('shows the DANFE authorization protocol even when the NF-e has divergences', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 3, filename: 'danfe-exemplo.pdf', created_at: '2028-02-14T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/3')) return jsonResponse({
        validation_id: 3, decision: 'CORRIGIR_STA', errors_count: 1, warnings_count: 0,
        summary: { nf_number: '987', sefaz_protocol: {
          number: '999990000000099', received_at: '2028-02-14T10:11:12', environment: 'production', source: 'danfe',
        } },
        checks: [], items_comparison: [], sta_message: '',
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '3')
    expect(await screen.findByText('NF-e já emitida na SEFAZ')).toBeVisible()
    expect(screen.getByText(/Protocolo de autorização no DANFE/)).toHaveTextContent('999990000000099')
    expect(screen.getByText(/Recebido em/)).toBeVisible()
  })

  it('warns when a saved DANFE validation contains values extracted with AI', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 3, filename: 'danfe-exemplo.pdf', created_at: '2028-02-14T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/3')) return jsonResponse({
        validation_id: 3, decision: 'CORRIGIR_STA', errors_count: 1, warnings_count: 0,
        summary: { nf_number: '987', ai_extracted_fields: ['issue_date'] },
        checks: [], items_comparison: [], sta_message: '',
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '3')
    expect(await screen.findByText('Dados complementados com IA')).toBeVisible()
  })

  it.each([
    'A NF está liberada para emissão/coleta.',
    'A NF já foi emitida na SEFAZ, conforme o protocolo no XML.',
  ])('shows and copies the release message for a homologation protocol with saved text: %s', async savedMessage => {
    const user = userEvent.setup()
    const writeText = vi.spyOn(navigator.clipboard, 'writeText')
    vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 2, filename: 'NF-exemplo.xml', created_at: '2026-12-19T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/2')) return jsonResponse({
        validation_id: 2, decision: 'LIBERAR', errors_count: 0, warnings_count: 0,
        summary: { sefaz_protocol: { number: '135260000000001', environment: 'homologation' } },
        checks: [], items_comparison: [], sta_message: savedMessage,
      })
      return jsonResponse([])
    })
    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '2')
    expect(await screen.findByText('Protocolo de homologação (teste)')).toBeVisible()
    expect(screen.queryByText('NF-e já emitida na SEFAZ')).not.toBeInTheDocument()
    expect(screen.queryByText('A NF já foi emitida na SEFAZ, conforme o protocolo no XML.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Autorizar emissão na SEFAZ' })).toBeEnabled()
    expect(screen.getByText('A NF está liberada para emissão/coleta.')).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Copiar mensagem' }))
    expect(writeText).toHaveBeenCalledWith('A NF está liberada para emissão/coleta.')
  })

  it('previews and copies a saved divergence email without sending it', async () => {
    const user = userEvent.setup()
    const html = '<html><body><table><tr><td>Divergência</td></tr></table></body></html>'
    const plain = '1. Divergência'
    let failPreview = true
    const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
      const path = String(input)
      if (path.endsWith('/modules')) return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} })
      if (path.endsWith('/validations')) return jsonResponse([
        { id: 2, filename: 'NF-exemplo.xml', created_at: '2026-12-19T10:00:00Z', status: 'pending' },
      ])
      if (path.endsWith('/validations/2')) return jsonResponse({
        validation_id: 2, decision: 'CORRIGIR_STA', errors_count: 1, warnings_count: 0, summary: { nf_number: '0002' },
        checks: [], items_comparison: [], reply_status: 'pending', replies: [],
      })
      if (path.endsWith('/reply/correction/preview')) {
        return failPreview ? jsonResponse({ detail: 'Validação não encontrada.' }, 404)
          : jsonResponse({ subject: 'Solicitação de correção — NF-e 0002', text_body: plain, html_body: html })
      }
      return jsonResponse([])
    })
    const write = vi.fn().mockResolvedValue(undefined)
    const writeText = vi.spyOn(navigator.clipboard, 'writeText')
    vi.spyOn(navigator.clipboard, 'write').mockImplementation(write)
    class TestClipboardItem {
      constructor(readonly data: Record<string, Blob>) {}
    }
    vi.stubGlobal('ClipboardItem', TestClipboardItem)

    render(<NfeValidator />)
    await user.selectOptions(await screen.findByLabelText('Validações recentes'), '2')
    const open = await screen.findByRole('button', { name: 'Prévia do e-mail' })
    expect(screen.queryByTitle('Prévia do e-mail de divergências')).not.toBeInTheDocument()
    await user.click(open)
    expect(await screen.findByText('Validação não encontrada.')).toBeVisible()
    expect(screen.queryByTitle('Prévia do e-mail de divergências')).not.toBeInTheDocument()

    failPreview = false
    await user.click(open)
    expect(await screen.findByTitle('Prévia do e-mail de divergências')).toHaveAttribute('srcdoc', html)
    expect(screen.getByText('Solicitação de correção — NF-e 0002')).toBeVisible()
    const copy = screen.getByRole('button', { name: 'Copiar formatado (Outlook)' })
    await user.click(copy)
    expect(await screen.findByText('E-mail formatado copiado.')).toBeVisible()
    const [{ data }] = write.mock.calls[0][0] as TestClipboardItem[]
    expect(data['text/html'].type).toBe('text/html')
    expect(data['text/plain'].type).toBe('text/plain')
    expect(await data['text/html'].text()).toBe(html)
    expect(await data['text/plain'].text()).toBe(plain)

    vi.stubGlobal('ClipboardItem', undefined)
    await user.click(copy)
    expect(await screen.findByText('E-mail copiado em texto simples.')).toBeVisible()
    expect(writeText).toHaveBeenCalledWith(plain)
    writeText.mockRejectedValueOnce(new Error('Clipboard denied'))
    await user.click(copy)
    expect(await screen.findByText(/não foi possível copiar/i)).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Fechar prévia do e-mail' }))
    expect(screen.queryByTitle('Prévia do e-mail de divergências')).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: 'POST' }))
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
              result: { validation_id: 10, summary: {} },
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
              result: { validation_id: 20, summary: {} },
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
      for (const [index, format] of ['xlsx', 'csv'].entries()) {
        expect(JSON.parse(String(exportCalls[index][1]?.body))).toMatchObject({
          rows: [{ document_id: 1, validation_id: 10 }, { document_id: 2, validation_id: 20 }], format,
        })
      }
    })
    expect(createUrl).toHaveBeenCalledTimes(2)
    expect(revokeUrl).toHaveBeenCalledTimes(2)
  })
})
