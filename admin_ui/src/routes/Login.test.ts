// Component tests for the Login route (task 21.2, Req 6.1, 6.2).
//
// Mocks `fetch` at the network level (rather than mocking the session
// store) so this exercises the real `login` export the same way
// `session.test.ts` does, while verifying the component's own behavior:
// wiring the form to `login`, disabling the submit button in flight, and
// displaying the single fixed error message verbatim on failure.
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import Login from './Login.svelte'

describe('Login route', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    window.location.hash = '#/login'
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('submitting valid credentials logs in and shows no error', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    const user = userEvent.setup()

    render(Login)

    await user.type(screen.getByLabelText('Username'), 'alice')
    await user.type(screen.getByLabelText('Password'), 'correct-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(window.location.hash).toBe('#/'))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/auth/login',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  it('submitting invalid credentials displays the returned error message', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Invalid credentials' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    const user = userEvent.setup()

    render(Login)

    await user.type(screen.getByLabelText('Username'), 'alice')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid credentials')
    expect(window.location.hash).toBe('#/login')
  })

  it('disables the submit button while the request is in flight', async () => {
    let resolveFetch!: (value: Response) => void
    fetchMock.mockReturnValueOnce(new Promise<Response>((resolve) => (resolveFetch = resolve)))
    const user = userEvent.setup()

    render(Login)

    await user.type(screen.getByLabelText('Username'), 'alice')
    await user.type(screen.getByLabelText('Password'), 'correct-password')

    const submitButton = screen.getByRole('button', { name: 'Sign in' })
    await user.click(submitButton)

    expect(submitButton).toBeDisabled()

    resolveFetch(new Response(JSON.stringify({}), { status: 200, headers: { 'Content-Type': 'application/json' } }))

    await waitFor(() => expect(submitButton).not.toBeDisabled())
  })
})
