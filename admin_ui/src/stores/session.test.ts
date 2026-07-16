// Unit tests for the session store (Req 6.1, 6.2, 6.5).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

// `navigate` writes to `window.location.hash`, which jsdom supports directly.
function currentHash(): string {
  return window.location.hash
}

describe('session store', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    window.location.hash = '#/login'
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('login: on success sets isAuthenticated true and navigates home', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { isAuthenticated, login } = await import('./session')

    await login('alice', 'correct-password')

    expect(get(isAuthenticated)).toBe(true)
    expect(currentHash()).toBe('#/')
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/auth/login',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  it('login: on failure keeps isAuthenticated false and rethrows the fixed error message', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Invalid credentials' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { isAuthenticated, login } = await import('./session')

    await expect(login('alice', 'wrong-password')).rejects.toMatchObject({
      status: 401,
      message: 'Invalid credentials',
    })
    expect(get(isAuthenticated)).toBe(false)
  })

  it('logout: calls the logout endpoint, resets state, and navigates to /login', async () => {
    const { isAuthenticated, logout } = await import('./session')
    isAuthenticated.set(true)
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
    window.location.hash = '#/'

    await logout()

    expect(get(isAuthenticated)).toBe(false)
    expect(currentHash()).toBe('#/login')
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/auth/logout',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  it('a 401 from any apiClient call flips isAuthenticated false and redirects to /login', async () => {
    const { apiClient } = await import('../lib/apiClient')
    const { isAuthenticated } = await import('./session')
    isAuthenticated.set(true)
    window.location.hash = '#/projects/1'

    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Authentication required' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    await expect(apiClient.get('/admin/api/projects')).rejects.toMatchObject({ status: 401 })

    expect(get(isAuthenticated)).toBe(false)
    expect(currentHash()).toBe('#/login')
  })
})
