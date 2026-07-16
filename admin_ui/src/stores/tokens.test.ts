// Unit tests for the tokens store (Req 11.5, 11.7, 11.9).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

describe('tokens store', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function jsonResponse(body: unknown, status = 200): Response {
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  const summary = {
    id: 'tok_1',
    projectId: 'proj_1',
    environmentId: null,
    tokenPrefix: 'evt_ab12',
    createdAt: '2024-01-01T00:00:00Z',
    revokedAt: null,
  }

  it('loadTokens: populates the store with the list from the Admin_API', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([summary]))

    const { tokens, loadTokens } = await import('./tokens')

    await loadTokens('proj_1')

    expect(get(tokens)).toEqual([summary])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/proj_1/tokens',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('createToken: appends only the summary to the store (no full value) and returns the full value to the caller', async () => {
    const created = { summary, fullValue: 'evt_ab12cdefghijklmnopqrstuvwx' }
    fetchMock.mockResolvedValueOnce(jsonResponse(created))

    const { tokens, createToken } = await import('./tokens')

    const result = await createToken('proj_1', undefined)

    expect(result).toEqual(created)

    const stored = get(tokens)
    expect(stored).toEqual([summary])
    // The stored entry must never carry the full token value.
    expect(stored[0]).not.toHaveProperty('fullValue')
    expect(JSON.stringify(stored)).not.toContain(created.fullValue)
  })

  it('createToken: on failure propagates the ApiError without mutating the store', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ field: 'environmentId', message: 'Environment not found' }, 422),
    )

    const { tokens, createToken } = await import('./tokens')

    await expect(createToken('proj_1', 'env_missing')).rejects.toMatchObject({
      status: 422,
      field: 'environmentId',
    })

    expect(get(tokens)).toEqual([])
  })

  it('revokeToken: on success updates that token entry to reflect revokedAt', async () => {
    const revoked = { ...summary, revokedAt: '2024-01-02T00:00:00Z' }
    fetchMock.mockResolvedValueOnce(jsonResponse(revoked))

    const { tokens, revokeToken } = await import('./tokens')
    tokens.set([summary])

    await revokeToken('tok_1')

    expect(get(tokens)).toEqual([revoked])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/tokens/tok_1/revoke',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  it('revokeToken: on failure leaves the token status unchanged and propagates the error', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ message: 'Token already revoked' }, 409))

    const { tokens, revokeToken } = await import('./tokens')
    tokens.set([summary])

    await expect(revokeToken('tok_1')).rejects.toMatchObject({
      status: 409,
      message: 'Token already revoked',
    })

    expect(get(tokens)).toEqual([summary])
  })
})
