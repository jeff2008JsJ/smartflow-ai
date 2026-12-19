import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import Documents from './Documents'

afterEach(() => {
  vi.restoreAllMocks()
})

it('clears the preview without deleting and requires confirmation to clear documents', async () => {
  const user = userEvent.setup()
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  let docs = [{ id: 3, original_name: 'arquivo.txt', size_bytes: 10, analysis: {}, created_at: '2026-12-19T10:00:00Z' }]
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (input === '/api/v1/documents/upload-config') return Response.json({})
    if (input === '/api/v1/documents') return Response.json(docs)
    if (input === '/api/v1/documents/3/text') return Response.json({ text: 'Conteúdo do arquivo', truncated: false })
    if (input === '/api/v1/documents/history' && init?.method === 'DELETE') {
      docs = []
      return new Response(null, { status: 204 })
    }
    throw new Error(`Unexpected URL: ${input}`)
  })
  render(<Documents askAssistant={vi.fn()} isAdmin />)
  await user.click(await screen.findByTitle('Ver conteúdo'))
  expect(await screen.findByText('Conteúdo do arquivo')).toBeVisible()
  await user.click(screen.getAllByRole('button', { name: 'Limpar tela' })[1])
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(screen.getByText('arquivo.txt')).toBeVisible()
  expect(confirm).not.toHaveBeenCalled()
  const clear = screen.getByRole('button', { name: 'Limpar histórico' })
  await user.click(clear)
  expect(screen.getByText('arquivo.txt')).toBeVisible()
  expect(fetch).not.toHaveBeenCalledWith('/api/v1/documents/history', expect.anything())
  await user.click(clear)
  await waitFor(() => expect(screen.getByText('Nenhum documento')).toBeVisible())
  expect(fetch).toHaveBeenCalledWith('/api/v1/documents/history', expect.objectContaining({ method: 'DELETE' }))
})

it.each([
  { label: 'shows the configured limit', response: () => Response.json({ max_upload_mb: 100 }), limit: 100 },
  { label: 'falls back when the limit is missing', response: () => Response.json({}), limit: 20 },
  { label: 'falls back when the request fails', response: () => new Response(null, { status: 503 }), limit: 20 },
])('$label with no documents', async ({ response, limit }) => {
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async input => {
    if (input === '/api/v1/documents/upload-config') return response()
    if (input === '/api/v1/documents') return Response.json([])
    throw new Error(`Unexpected URL: ${input}`)
  })

  render(<Documents askAssistant={vi.fn()} />)
  expect(await screen.findByText(`até ${limit} MB por arquivo`, { exact: false })).toBeVisible()
  expect(await screen.findByText('Nenhum documento')).toBeVisible()
  expect(fetchMock).toHaveBeenCalledWith('/api/v1/documents/upload-config', expect.anything())
})
