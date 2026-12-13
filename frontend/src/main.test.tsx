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

describe('App authentication & recovery flows', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    history.replaceState(null, '', '/')
  })

  it('opens directly in first-access setup mode when bootstrap-status returns needs_setup=true', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ needs_setup: true }))
    render(<App />)
    expect(await screen.findByText('Configure a plataforma')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Nome da empresa')).toBeInTheDocument()
  })

  it('submits forgot-password request and displays confirmation notice', async () => {
    const user = userEvent.setup()
    const fetchMock = vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ needs_setup: false }))
      .mockResolvedValueOnce(jsonResponse({ message: 'Se o e-mail estiver cadastrado, enviaremos as instruções de recuperação.', smtp_configured: true }))

    render(<App />)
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
    expect(await screen.findByText('Bem-vindo de volta')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /escuro/i }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem('sf_theme_mode')).toBe('dark')

    await user.click(screen.getByRole('button', { name: /claro/i }))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem('sf_theme_mode')).toBe('light')

    await user.click(screen.getByRole('button', { name: /automático/i }))
    expect(localStorage.getItem('sf_theme_mode')).toBe('auto')
  })

  it('opens Termos de Uso and Política de Privacidade (LGPD) from login and cookie banner', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse({ needs_setup: false }))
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
