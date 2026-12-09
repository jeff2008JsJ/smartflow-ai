import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, can, fmtSize, token, type User } from './api'

describe('api client and helpers', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('stores and injects bearer token on requests', async () => {
    token.set('jwt-demo')
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    const data = await api<{ ok: boolean }>('/api/v1/health')
    expect(data).toEqual({ ok: true })
    const [, init] = fetchMock.mock.calls[0]
    expect((init?.headers as Headers).get('Authorization')).toBe('Bearer jwt-demo')
  })

  it('handles 204 responses and formats FastAPI error details', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Credenciais inválidas.' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: [{ loc: ['body', 'email'] }] }), {
          status: 422,
          headers: { 'Content-Type': 'application/json' },
        }),
      )

    expect(await api('/api/v1/auth/logout', { method: 'POST' })).toBeUndefined()
    await expect(api('/api/v1/auth/login', { method: 'POST', json: {} })).rejects.toMatchObject({
      status: 401,
      message: 'Credenciais inválidas.',
    })
    await expect(api('/api/v1/auth/login', { method: 'POST', json: {} })).rejects.toThrow(ApiError)
  })

  it('evaluates role permissions and formats file sizes', () => {
    const member: User = { id: 1, company_id: 1, company_name: 'ACME', name: 'Ana', email: 'a@a.com', role: 'member', is_platform_admin: false }
    const admin: User = { ...member, role: 'admin' }
    expect(can(member, 'member')).toBe(true)
    expect(can(member, 'manager')).toBe(false)
    expect(can(admin, 'admin')).toBe(true)
    expect(fmtSize(512)).toBe('1 KB')
    expect(fmtSize(2 * 1024 * 1024)).toBe('2.0 MB')
  })
})
