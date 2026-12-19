import { render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import Documents from './Documents'

afterEach(() => {
  vi.restoreAllMocks()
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
