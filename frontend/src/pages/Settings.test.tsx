import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Branding, User } from '../api'
import Settings from './Settings'

const adminUser: User = {
  id: 1,
  company_id: 1,
  company_name: 'Empresa Teste',
  name: 'Maria Admin',
  email: 'maria@empresa.com',
  role: 'admin',
  is_platform_admin: true,
}

const defaultBranding: Branding = {
  brand_name: 'SmartFlow',
  logo_url: '',
  primary_color: '#1b3556',
  accent_color: '#287c87',
  company_name: 'Empresa Teste',
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('Settings (invites & Stripe billing)', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('shows SMTP delivery confirmation when creating an invite', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/v1/users/invitations') && init?.method === 'POST') {
        return jsonResponse({ email: 'novo@empresa.com', role: 'manager', invite_url: 'https://app.test/?convite=abc', email_sent: true }, 201)
      }
      if (url.includes('/api/v1/users/invitations')) return jsonResponse([])
      if (url.includes('/api/v1/users')) return jsonResponse([adminUser])
      return jsonResponse([])
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Usuários" />)
    await user.type(await screen.findByPlaceholderText('nome@empresa.com'), 'novo@empresa.com')
    await user.click(screen.getByRole('button', { name: /gerar convite/i }))

    expect(await screen.findByText(/convite enviado por e-mail/i)).toBeInTheDocument()
  })

  it('triggers Stripe checkout and shows customer portal button when Stripe is configured', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/v1/company/subscription')) {
        return jsonResponse({
          plan: 'free',
          plan_label: 'Gratuito',
          status: 'active',
          usage: { users: 1, automations: 0, integrations: 0, documents: 0 },
          limits: { users: 3, automations: 5, integrations: 2, documents: 50 },
        })
      }
      if (url.includes('/api/v1/plans')) {
        return jsonResponse([
          { id: 'free', name: 'Gratuito', price_brl: 0, limits: { users: 3, automations: 5, integrations: 2, documents: 50, storage_mb: 100, ai_messages_month: 50 } },
          { id: 'pro', name: 'Profissional', price_brl: 299, limits: { users: 20, automations: 50, integrations: 20, documents: 2000, storage_mb: 5120, ai_messages_month: 2000 } },
        ])
      }
      if (url.includes('/api/v1/billing/status')) {
        return jsonResponse({ configured: true, available_plans: ['pro', 'enterprise'], has_customer: true })
      }
      if (url.includes('/api/v1/billing/checkout') && init?.method === 'POST') {
        return jsonResponse({ checkout_url: 'https://checkout.stripe.com/session_123' })
      }
      return jsonResponse([])
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Plano" />)
    expect(await screen.findByRole('button', { name: /gerenciar assinatura/i })).toBeInTheDocument()
    const upgradeBtn = await screen.findByRole('button', { name: /assinar com stripe/i })
    await user.click(upgradeBtn)

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/v1/billing/checkout', expect.objectContaining({ method: 'POST' }))
    })
  })

  it('applies 1-click RPTG preset and saves per-company NF-e rules in Módulos tab', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/v1/company/modules') && init?.method === 'PUT') {
        return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: JSON.parse(String(init.body)).nfe_config, rptg_preset: {} })
      }
      if (url.includes('/api/v1/company/modules')) {
        return jsonResponse({
          enabled_modules: { nfe_validator: true },
          nfe_config: { recipient_cnpj: '', allowed_ncms: [], allowed_csts: [], ipi_rate: null, icms_sp_rate: null, icms_other_rate: null, require_fob: false, require_volumes_weight: true, partner_label: 'fornecedor', use_rptg_workbook: false },
          rptg_preset: { recipient_cnpj: '11.222.333/0001-81', allowed_ncms: ['84189900'], allowed_csts: ['0102', '400', '0900'], ipi_rate: 15, icms_sp_rate: 18, icms_other_rate: 12, require_fob: true, require_volumes_weight: true, partner_label: 'parceiro', use_rptg_workbook: true },
        })
      }
      return jsonResponse([])
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Módulos" />)
    await user.click(await screen.findByRole('button', { name: /aplicar modelo padrão/i }))
    expect(screen.getByDisplayValue('11.222.333/0001-81')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /salvar regras da empresa/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/v1/company/modules', expect.objectContaining({ method: 'PUT' }))
    })
  })

  it('saves and clears per-company correction instructions and email signature', async () => {
    const user = userEvent.setup()
    let config = { correction_guidelines: '', email_signature: '' }
    const saved: typeof config[] = []
    const savedReplyTo: string[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      if (!String(input).endsWith('/company/modules')) return jsonResponse([])
      if (init?.method === 'PUT') {
        const { correction_guidelines, email_signature } = JSON.parse(String(init.body)).nfe_config
        savedReplyTo.push(JSON.parse(String(init.body)).nfe_config.reply_to)
        config = { correction_guidelines, email_signature }
        saved.push(config)
      }
      return jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: config })
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Módulos" />)
    const guidelines = await screen.findByRole('textbox', { name: /orientações para correção/i })
    const signature = screen.getByRole('textbox', { name: /assinatura de e-mail/i })
    const replyTo = screen.getByRole('textbox', { name: /e-mail para receber respostas/i })
    expect(guidelines).toHaveValue('')
    expect(signature).toHaveValue('')
    await user.type(guidelines, 'Envie o XML{Enter}Informe o pedido')
    await user.type(signature, 'Equipe Fiscal{Enter}Empresa Exemplo')
    await user.type(replyTo, 'fiscal@example.com')
    const save = screen.getByRole('button', { name: /salvar regras da empresa/i })
    await user.click(save)
    expect(await screen.findByText('Regras do Validador NF-e salvas para esta empresa.')).toBeVisible()
    expect(saved).toEqual([{ correction_guidelines: 'Envie o XML\nInforme o pedido', email_signature: 'Equipe Fiscal\nEmpresa Exemplo' }])
    expect(savedReplyTo).toEqual(['fiscal@example.com'])
    expect(guidelines).toHaveValue(saved[0].correction_guidelines)
    expect(signature).toHaveValue(saved[0].email_signature)
    await user.clear(guidelines)
    await user.clear(signature)
    await user.click(save)
    expect(await screen.findByText('Regras do Validador NF-e salvas para esta empresa.')).toBeVisible()
    expect(saved[1]).toEqual({ correction_guidelines: '', email_signature: '' })
  })

  it('configures and tests Email/WhatsApp alerts in Alertas tab', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/v1/alerts/config') && init?.method === 'PUT') {
        return jsonResponse({ ...JSON.parse(String(init.body)), has_whatsapp_token: true, smtp_configured: true, allow_private_webhooks: true })
      }
      if (url.includes('/api/v1/alerts/config')) {
        return jsonResponse({
          enabled: false,
          email_enabled: true,
          email_recipients: '',
          whatsapp_enabled: false,
          whatsapp_provider: 'webhook',
          whatsapp_url: '',
          whatsapp_phone: '',
          whatsapp_phone_number_id: '',
          has_whatsapp_token: false,
          notify_nfe_divergence: true,
          notify_process_overdue: true,
          notify_process_due_soon: true,
          due_soon_days: 2,
          smtp_configured: true,
          allow_private_webhooks: true,
        })
      }
      if (url.includes('/api/v1/alerts/test') && init?.method === 'POST') {
        return jsonResponse({ sent: 1, failed: 0, deliveries: [{ id: 1, channel: 'email', recipient: 'fiscal@empresa.com', status: 'sent', detail: 'OK' }] })
      }
      if (url.includes('/api/v1/alerts/logs')) {
        return jsonResponse([{ id: 1, event_type: 'test', channel: 'email', recipient: 'fiscal@empresa.com', status: 'sent', detail: 'E-mail enviado via SMTP.', created_at: '2026-12-19T12:00:00Z' }])
      }
      return jsonResponse([])
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Alertas" />)
    await user.type(await screen.findByPlaceholderText(/fiscal@empresa\.com/i), 'fiscal@empresa.com')
    await user.click(screen.getByRole('button', { name: /salvar alertas/i }))
    expect(await screen.findByText(/configuração de alertas salva/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /testar alerta/i }))
    expect(await screen.findByText(/teste concluído: 1 enviado/i)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/alerts/test', expect.objectContaining({ method: 'POST' }))
  })

  it('generates Asaas BRL checkout invoice link in Plano tab', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.includes('/api/v1/company/subscription')) {
        return jsonResponse({
          plan: 'free',
          plan_name: 'Gratuito',
          status: 'active',
          usage: { users: 1, automations: 0, integrations: 0, documents: 0 },
          limits: { users: 3, automations: 5, integrations: 2, documents: 50 },
        })
      }
      if (url.includes('/api/v1/plans')) {
        return jsonResponse([
          { id: 'free', name: 'Gratuito', price_brl: 0, limits: { users: 3 } },
          { id: 'pro', name: 'Profissional', price_brl: 199, limits: { users: 20 } },
        ])
      }
      if (url.includes('/api/v1/billing/status')) {
        return jsonResponse({
          configured: false,
          available_plans: [],
          has_customer: false,
          stripe: { configured: false, available_plans: [], has_customer: false, webhook_configured: false },
          asaas: { configured: true, environment: 'sandbox', available_plans: ['pro'], prices_brl: { pro: 199 }, has_customer: false, has_subscription: false, webhook_configured: true },
        })
      }
      if (url.includes('/api/v1/billing/asaas/checkout') && init?.method === 'POST') {
        return jsonResponse({ checkout_url: 'https://sandbox.asaas.com/i/pay_001', value_brl: 199 })
      }
      return jsonResponse([])
    })

    render(<Settings user={adminUser} branding={defaultBranding} onBranding={vi.fn()} initialTab="Plano" />)
    const btn = await screen.findByRole('button', { name: /assinar com asaas/i })
    await user.click(btn)

    expect(await screen.findByText(/link de pagamento asaas gerado/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /abrir fatura no asaas/i })).toHaveAttribute('href', 'https://sandbox.asaas.com/i/pay_001')
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/billing/asaas/checkout', expect.objectContaining({ method: 'POST' }))
  })
})
