import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Help from './Help'

describe('Central de ajuda', () => {
  afterEach(() => vi.restoreAllMocks())

  it('only shows diagnostics for company admins', () => {
    render(<Help back={vi.fn()} />)
    expect(screen.queryByRole('heading', { name: 'Assistente de diagnóstico' })).not.toBeInTheDocument()
  })

  it.each(['ai', 'basic'])('displays the diagnostics response in %s mode', async mode => {
    const user = userEvent.setup()
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({
      mode, answer: mode === 'ai' ? 'Revise o servidor de e-mail.' : '',
      checks: [{
        id: 'smtp', label: 'Envio de e-mail (SMTP)', status: 'warning',
        detail: 'A configuração de envio está incompleta.', next_step: 'Confira os alertas em Configurações.',
      }],
    }), { headers: { 'Content-Type': 'application/json' } }))
    render(<Help back={vi.fn()} isAdmin />)
    await user.type(screen.getByLabelText('Descreva o problema (opcional)'), 'O e-mail não sai')
    await user.click(screen.getByRole('button', { name: 'Executar diagnóstico' }))
    expect(await screen.findByRole('heading', { name: mode === 'ai' ? 'Orientação da IA' : 'Diagnóstico básico' })).toBeVisible()
    expect(screen.getByText('A configuração de envio está incompleta.', { exact: false })).toHaveTextContent('Confira os alertas em Configurações.')
    expect(fetch).toHaveBeenCalledWith('/api/v1/diagnostics', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ problem: 'O e-mail não sai' }),
    }))
  })
})
