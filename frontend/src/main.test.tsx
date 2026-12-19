import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './main'

function jsonResponse(body: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: status === 204 ? {} : { 'Content-Type': 'application/json' },
  })
}

describe('App landing, demo, authentication & recovery flows', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    sessionStorage.clear()
    history.replaceState(null, '', '/')
  })

  it('opens directly in first-access setup mode when bootstrap-status returns needs_setup=true', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ needs_setup: true }))
    render(<App />)
    expect(await screen.findByText('Configure a plataforma')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Nome da empresa')).toBeInTheDocument()
  })

  it('shows public commercial landing page when needs_setup=false and supports 1-click demo login', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.endsWith('/api/v1/auth/bootstrap-status')) return Promise.resolve(jsonResponse({ needs_setup: false }))
      if (url.endsWith('/api/v1/auth/demo-login')) {
        return Promise.resolve(jsonResponse({
          access_token: 'demo-jwt-token',
          token_type: 'bearer',
          user: {
            id: 99,
            company_id: 99,
            company_name: 'Horizonte Soluções (Demo)',
            name: 'Visitante Demo',
            email: 'demo@smartflow.exemplo',
            role: 'admin',
            is_platform_admin: false,
            is_demo: true,
          },
        }))
      }
      if (url.endsWith('/api/v1/company/modules')) return Promise.resolve(jsonResponse({ enabled_modules: { nfe_validator: true }, nfe_config: {} }))
      if (url.endsWith('/api/v1/company/branding')) return Promise.resolve(jsonResponse({ brand_name: 'Horizonte Soluções (Demo)', logo_url: '', primary_color: '#173b65', accent_color: '#0f766e', company_name: 'Horizonte Soluções (Demo)' }))
      if (url.endsWith('/api/v1/reports/summary')) {
        return Promise.resolve(jsonResponse({
          processes: { total: 3, by_status: { todo: 1, in_progress: 1, done: 1 }, overdue: 0, open: 2 },
          automations: { active: 1, runs_30d: 0, success_30d: 0, failed_30d: 0 },
          hours_saved_30d: 0,
          daily_runs: [],
          usage: { plan: 'pro', limits: {} },
        }))
      }
      return Promise.resolve(jsonResponse([]))
    })

    render(<App />)
    expect(await screen.findByText(/Automatize NF-e, documentos e processos/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /testar demonstração em 1 clique/i }))

    expect(await screen.findByText(/Modo demonstração:/i)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/auth/demo-login', expect.objectContaining({ method: 'POST' }))
  })

  it('navigates from landing to login and submits forgot-password request', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ needs_setup: false }))
      .mockResolvedValueOnce(jsonResponse({ message: 'Se o e-mail estiver cadastrado, enviaremos as instruções de recuperação.', smtp_configured: true }))

    render(<App />)
    await user.click(await screen.findByRole('button', { name: /^entrar$/i }))
    expect(await screen.findByText('Bem-vindo de volta')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /esqueci minha senha/i }))
    await user.type(screen.getByPlaceholderText('nome@empresa.com'), 'admin@empresa.com')
    await user.click(screen.getByRole('button', { name: /enviar link de recuperação/i }))

    expect(await screen.findByText(/enviaremos as instruções de recuperação/i)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/auth/forgot-password', expect.objectContaining({ method: 'POST' }))
  })

  it('renders reset-password screen when ?redefinir= token is present and calls reset-password API', async () => {
    const user = userEvent.setup()
    history.replaceState(null, '', '/?redefinir=token-de-teste-com-mais-de-20-caracteres')
    const fetchMock = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ needs_setup: false }))
      .mockResolvedValueOnce(jsonResponse(null, 204))

    render(<App />)
    expect(await screen.findByText('Crie uma nova senha')).toBeInTheDocument()
    await user.type(screen.getByPlaceholderText('Digite sua senha'), 'nova-senha-super-123')
    await user.click(screen.getByRole('button', { name: /redefinir senha/i }))

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/v1/auth/reset-password', expect.objectContaining({ method: 'POST' }))
    })
    expect(await screen.findByText(/senha redefinida com sucesso/i)).toBeInTheDocument()
  })

  it('shows LGPD cookie consent banner and persists user preference', async () => {
    localStorage.clear()
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ needs_setup: false }))

    render(<App />)
    expect(await screen.findByText(/Usamos cookies \(LGPD\)/i)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /apenas essenciais/i }))

    expect(screen.queryByText(/Usamos cookies \(LGPD\)/i)).not.toBeInTheDocument()
    const saved = JSON.parse(localStorage.getItem('sf_cookie_consent_v1') || '{}')
    expect(saved.essential).toBe(true)
    expect(saved.preferences).toBe(false)
    expect(saved.analytics).toBe(false)
  })

  it('switches between Light, Dark, and Auto theme modes and persists choice', async () => {
    localStorage.clear()
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ needs_setup: false }))

    render(<App />)
    expect(await screen.findByText(/Automatize NF-e, documentos e processos/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /escuro/i }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('sf_theme_mode')).toBe('dark')

    await user.click(screen.getByRole('button', { name: /claro/i }))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem('sf_theme_mode')).toBe('light')

    await user.click(screen.getByRole('button', { name: /automático/i }))
    expect(localStorage.getItem('sf_theme_mode')).toBe('auto')
  })

  it('opens Termos de Uso and Política de Privacidade (LGPD) from landing and cookie banner', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ needs_setup: false }))
    const user = userEvent.setup()
    render(<App />)

    const termsButtons = await screen.findAllByRole('button', { name: /termos de uso/i })
    await user.click(termsButtons[0])
    expect(await screen.findByText(/1\. Objeto e aceitação/i)).toBeInTheDocument()
    expect(screen.getByText(/Aviso ao operador/i)).toBeInTheDocument()

    const privacyBtns = screen.getAllByRole('button', { name: /política de privacidade \(lgpd\)/i })
    await user.click(privacyBtns[0])
    expect(await screen.findByText(/1\. Compromisso com a LGPD/i)).toBeInTheDocument()
    expect(screen.getByText(/Encarregado pelo Tratamento de Dados \(DPO\)/i)).toBeInTheDocument()
  })
})
