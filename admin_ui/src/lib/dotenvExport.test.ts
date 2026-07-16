// Unit tests for buildDotenvExport (task 21.6, Req 10.2).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

describe('buildDotenvExport', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('builds KEY=VALUE lines for a mix of secret and non-secret Variables, revealing secrets fresh', async () => {
    const listData = [
      { id: 'v1', key: 'PORT', value: '3000', secret_flag: false },
      { id: 'v2', key: 'API_KEY', value: null, secret_flag: true },
    ]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(listData), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ value: 'sk-live-123' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { buildDotenvExport } = await import('./dotenvExport')

    const result = await buildDotenvExport('p1', 'e1')

    expect(result).toBe('PORT=3000\nAPI_KEY=sk-live-123')
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      '/admin/api/environments/e1/variables',
      expect.objectContaining({ method: 'GET' }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      '/admin/api/variables/v2/reveal',
      expect.objectContaining({ method: 'POST' }),
    )
  })

  it('returns an empty string for an Environment with zero Variables', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { buildDotenvExport } = await import('./dotenvExport')

    const result = await buildDotenvExport('p1', 'e1')

    expect(result).toBe('')
  })

  it('propagates a load failure without calling reveal', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Environment not found' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { buildDotenvExport } = await import('./dotenvExport')

    await expect(buildDotenvExport('p1', 'e1')).rejects.toMatchObject({
      status: 404,
      message: 'Environment not found',
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('propagates a reveal failure for a secret Variable', async () => {
    const listData = [{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(listData), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Unable to decrypt value' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { buildDotenvExport } = await import('./dotenvExport')

    await expect(buildDotenvExport('p1', 'e1')).rejects.toMatchObject({
      status: 500,
      message: 'Unable to decrypt value',
    })
  })
})
