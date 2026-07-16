// Component tests for the TokenList route (task 21.7, Req 11.1-11.10).
//
// Mocks `fetch` at the network level so this exercises the real
// tokens/environments stores, while verifying the component's own wiring:
// create success (Project-only and Environment-scoped) showing the
// one-time display, create rejection showing a field/form error without
// any one-time display, the render-failure retry path, dismiss disabling
// further redisplay, the token list never rendering a full value, and
// revoke confirm/success/failure.
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import TokenList from './TokenList.svelte'
import { tokens } from '../stores/tokens'
import { environments } from '../stores/environments'
import * as prepareTokenDisplayModule from '../lib/prepareTokenDisplay'

describe('TokenList route', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    tokens.set([])
    environments.set([])
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    tokens.set([])
    environments.set([])
  })

  function jsonResponse(body: unknown, status = 200) {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }

  const params = { projectId: 'p1' }

  const summary = {
    id: 'tok_1',
    projectId: 'p1',
    environmentId: null,
    tokenPrefix: 'evt_ab12',
    createdAt: '2024-01-01T00:00:00Z',
    revokedAt: null,
  }

  function mockInitialLoad(tokenList: unknown[] = [], environmentList: unknown[] = []) {
    // $effect fires loadTokens and loadEnvironments; order between the two
    // isn't guaranteed, so respond to both regardless of call order using
    // mockImplementation keyed on the path.
    fetchMock.mockImplementation((url: string) => {
      if (url.includes('/tokens')) return Promise.resolve(jsonResponse(tokenList))
      if (url.includes('/environments')) return Promise.resolve(jsonResponse(environmentList))
      return Promise.resolve(jsonResponse({ message: 'unexpected' }, 500))
    })
  }

  // Req 11.1
  it('create with Project-only scope succeeds and shows the one-time display with the full value', async () => {
    mockInitialLoad([], [])
    const created = { summary, fullValue: 'evt_ab12cdefghijklmnopqrstuvwx' }
    fetchMock.mockImplementationOnce((url: string) => Promise.resolve(jsonResponse([]))) // tokens load
    fetchMock.mockImplementationOnce((url: string) => Promise.resolve(jsonResponse([]))) // environments load
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created))) // create
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')

    await user.click(screen.getByRole('button', { name: 'Create token' }))

    expect(await screen.findByDisplayValue(created.fullValue)).toBeInTheDocument()
  })

  // Req 11.1, 11.2 (environment scope)
  it('create with an Environment scope succeeds and shows the one-time display', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([]))) // tokens load
    fetchMock.mockImplementationOnce(() =>
      Promise.resolve(jsonResponse([{ id: 'env_1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }])),
    ) // environments load
    const created = {
      summary: { ...summary, environmentId: 'env_1' },
      fullValue: 'evt_zzzz1234567890abcdefghijk',
    }
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created))) // create
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')

    const select = screen.getByLabelText('Environment scope')
    await user.selectOptions(select, 'env_1')
    await user.click(screen.getByRole('button', { name: 'Create token' }))

    expect(await screen.findByDisplayValue(created.fullValue)).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/p1/tokens',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ environmentId: 'env_1' }),
      }),
    )
  })

  // Req 11.8
  it('create rejection shows a field-level error and does not show a one-time display', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([]))) // tokens load
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([]))) // environments load
    fetchMock.mockImplementationOnce(() =>
      Promise.resolve(jsonResponse({ field: 'environmentId', message: 'Environment not found' }, 422)),
    )
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')

    await user.click(screen.getByRole('button', { name: 'Create token' }))

    expect(await screen.findByText('Environment not found')).toBeInTheDocument()
    expect(screen.queryByLabelText('API token value')).not.toBeInTheDocument()
  })

  // Req 11.2 (Copy button wired through OneTimeTokenDisplay) + success Toast
  it("the one-time display's Copy button copies the value and shows a success toast", async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    const created = { summary, fullValue: 'evt_copytest1234567890abcdef' }
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created)))
    const user = userEvent.setup()
    // `userEvent.setup()` installs its own `navigator.clipboard` stub, so
    // the mock must be installed after it (see EnvironmentDetail.test.ts).
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')
    await user.click(screen.getByRole('button', { name: 'Create token' }))
    await screen.findByDisplayValue(created.fullValue)

    await user.click(screen.getByRole('button', { name: 'Copy' }))

    expect(writeText).toHaveBeenCalledWith(created.fullValue)
    expect(await screen.findByRole('status')).toHaveTextContent('Copied to clipboard')
  })

  // Req 11.10
  it('a copy failure keeps the display visible and shows an error', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    const created = { summary, fullValue: 'evt_failcopy1234567890abcdef' }
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created)))
    const user = userEvent.setup()
    const writeText = vi.fn().mockRejectedValue(new Error('denied'))
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')
    await user.click(screen.getByRole('button', { name: 'Create token' }))
    await screen.findByDisplayValue(created.fullValue)

    await user.click(screen.getByRole('button', { name: 'Copy' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/failed to copy/i)
    expect(screen.getByDisplayValue(created.fullValue)).toBeInTheDocument()
  })

  // Req 11.3
  it('clicking Dismiss/Done hides the display and it cannot be shown again without creating a new token', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    const created = { summary, fullValue: 'evt_dismiss1234567890abcdef' }
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created)))
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')
    await user.click(screen.getByRole('button', { name: 'Create token' }))
    await screen.findByDisplayValue(created.fullValue)

    await user.click(screen.getByRole('button', { name: "Done — I've copied it" }))

    expect(screen.queryByDisplayValue(created.fullValue)).not.toBeInTheDocument()
    expect(screen.queryByLabelText('API token value')).not.toBeInTheDocument()
  })

  // Req 11.4
  it('the retry-on-render-failure path retains the token and re-attempts display on retry', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    const created = { summary, fullValue: 'evt_retry1234567890abcdefgh' }
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse(created)))
    const user = userEvent.setup()

    const prepareSpy = vi.spyOn(prepareTokenDisplayModule, 'prepareTokenDisplay')
    prepareSpy.mockImplementationOnce(() => {
      throw new Error('simulated render failure')
    })

    render(TokenList, { params })
    await screen.findByText('No tokens yet. Create one above to get started.')
    await user.click(screen.getByRole('button', { name: 'Create token' }))

    // The render-failure path is shown instead of the one-time display,
    // and the created token is not lost.
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument()
    expect(screen.queryByDisplayValue(created.fullValue)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByDisplayValue(created.fullValue)).toBeInTheDocument()
  })

  // Req 11.5
  it('the token list shows prefix/createdAt/revocation status and never renders the full value', async () => {
    mockInitialLoad(
      [
        summary,
        { ...summary, id: 'tok_2', tokenPrefix: 'evt_zz99', revokedAt: '2024-02-01T00:00:00Z' },
      ],
      [],
    )

    render(TokenList, { params })

    expect(await screen.findByText(/evt_ab12/)).toBeInTheDocument()
    expect(screen.getByText(/evt_zz99/)).toBeInTheDocument()
    expect(screen.getByText('Active')).toBeInTheDocument()
    expect(screen.getByText('Revoked')).toBeInTheDocument()
    expect(document.body.innerHTML).not.toMatch(/evt_[a-z0-9]{20,}/i)
  })

  // Req 11.6
  it('clicking Revoke opens the ConfirmDialog', async () => {
    mockInitialLoad([summary], [])
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText(/evt_ab12/)

    await user.click(screen.getByRole('button', { name: 'Revoke evt_ab12' }))

    expect(await screen.findByText('Revoke API token')).toBeInTheDocument()
  })

  // Req 11.7
  it('confirmed revoke updates the row status to Revoked', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([summary])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() =>
      Promise.resolve(jsonResponse({ ...summary, revokedAt: '2024-03-01T00:00:00Z' })),
    )
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText(/evt_ab12/)

    await user.click(screen.getByRole('button', { name: 'Revoke evt_ab12' }))
    await user.click(await screen.findByRole('button', { name: 'Revoke', hidden: false }))

    await waitFor(() => expect(screen.getByText('Revoked')).toBeInTheDocument())
  })

  // Req 11.9
  it('a rejected revoke leaves the row status unchanged and shows an error', async () => {
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([summary])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse([])))
    fetchMock.mockImplementationOnce(() => Promise.resolve(jsonResponse({ message: 'Token already revoked' }, 409)))
    const user = userEvent.setup()

    render(TokenList, { params })
    await screen.findByText(/evt_ab12/)

    await user.click(screen.getByRole('button', { name: 'Revoke evt_ab12' }))
    await user.click(await screen.findByRole('button', { name: 'Revoke', hidden: false }))

    expect(await screen.findByText('Token already revoked')).toBeInTheDocument()
    expect(screen.getByText('Active')).toBeInTheDocument()
  })
})
