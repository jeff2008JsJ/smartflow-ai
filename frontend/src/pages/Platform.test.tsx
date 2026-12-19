import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
import Platform from './Platform'

afterEach(() => vi.restoreAllMocks())

it('only offers deletion for eligible clients and requires their exact name', async () => {
  const user = userEvent.setup()
  const base = { plan: 'free', plan_name: 'Gratuito', status: 'active', limits: {}, usage: {} }
  let companies = [
    { ...base, id: 1, name: 'Empresa da plataforma', can_delete: false },
    { ...base, id: 2, name: 'Empresa Demo', can_delete: false },
    { ...base, id: 3, name: 'Empresa Cliente', can_delete: true },
  ]
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (init?.method === 'DELETE') {
      companies = companies.filter(c => c.id !== 3)
      return new Response(null, { status: 204 })
    }
    return Response.json(String(input).endsWith('/companies') ? companies : [])
  })

  render(<Platform />)
  await user.click(await screen.findByRole('button', { name: 'Excluir empresa Empresa Cliente' }))
  expect(screen.queryByRole('button', { name: 'Excluir empresa Empresa da plataforma' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Excluir empresa Empresa Demo' })).not.toBeInTheDocument()
  const dialog = within(screen.getByRole('dialog', { name: /Excluir empresa · Empresa Cliente/ }))
  const name = dialog.getByRole('textbox', { name: /digite o nome/i })
  const submit = dialog.getByRole('button', { name: 'Excluir empresa' })
  expect(submit).toBeDisabled()
  await user.type(name, 'empresa Cliente')
  expect(submit).toBeDisabled()
  await user.clear(name)
  await user.type(name, 'Empresa Cliente')
  expect(submit).toBeEnabled()
  await user.click(submit)

  expect(fetchMock).toHaveBeenCalledWith('/api/v1/platform/companies/3', expect.objectContaining({
    method: 'DELETE',
    body: JSON.stringify({ company_name: 'Empresa Cliente' }),
  }))
  await waitFor(() => expect(screen.queryByText('Empresa Cliente')).not.toBeInTheDocument())
  expect(screen.getByText('Empresa da plataforma')).toBeInTheDocument()
  expect(screen.getByText('Empresa Demo')).toBeInTheDocument()
})
