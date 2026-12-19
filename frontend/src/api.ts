export type User = { id: number; company_id: number; company_name: string; name: string; email: string; role: Role; is_platform_admin: boolean; is_demo?: boolean }
export type Role = 'admin' | 'manager' | 'member'
export type AuthResponse = { access_token: string; token_type: string; user: User }
export type Branding = { brand_name: string; logo_url: string; primary_color: string; accent_color: string; company_name: string }

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? ''
const TOKEN_KEY = 'sf_access_token'

export const token = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t: string) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

function errorMessage(data: any, status: number): string {
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail)) return 'Confira os campos: ' + data.detail.map((d: any) => d.loc?.slice(-1)[0]).filter(Boolean).join(', ')
  return status >= 500 ? 'Erro no servidor. Tente novamente.' : 'Não foi possível concluir a operação.'
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const t = token.get()
  if (t) headers.set('Authorization', `Bearer ${t}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  let res: Response
  try { res = await fetch(BASE + path, { ...init, headers }) }
  catch { throw new ApiError(0, 'Falha de conexão com o servidor. Verifique se a API está ativa.') }
  if (res.status === 401 && t) window.dispatchEvent(new Event('sf:unauthorized'))
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw new ApiError(res.status, errorMessage(data, res.status))
  }
  return res
}

export async function api<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = init
  const res = await raw(path, json !== undefined ? { ...rest, body: JSON.stringify(json) } : rest)
  return (res.status === 204 ? undefined : await res.json()) as T
}

export async function upload<T = any>(path: string, file: File): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  return api<T>(path, { method: 'POST', body: form })
}

export async function download(path: string, filename: string): Promise<void> {
  const blob = await (await raw(path)).blob()
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  a.click()
  URL.revokeObjectURL(url)
}

export async function downloadPost(path: string, json: unknown, filename: string): Promise<void> {
  const blob = await (await raw(path, { method: 'POST', body: JSON.stringify(json) })).blob()
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  a.click()
  URL.revokeObjectURL(url)
}

export const assetUrl = (url: string) => (url.startsWith('/') ? BASE + url : url)

export const roleLabel: Record<string, string> = { admin: 'Administrador', manager: 'Gestor', member: 'Colaborador' }
export const can = (user: User, min: Role) => ({ member: 1, manager: 2, admin: 3 }[user.role] ?? 0) >= { member: 1, manager: 2, admin: 3 }[min]
export const fmtDate = (v?: string | null) => (v ? new Date(v.length === 10 ? v + 'T12:00:00' : v).toLocaleDateString('pt-BR') : '—')
export const fmtDateTime = (v?: string | null) => (v ? new Date(v.endsWith('Z') || v.includes('+') ? v : v + 'Z').toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '—')
export const fmtSize = (b: number) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`)
