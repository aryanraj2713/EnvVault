// Unit tests for the environments store (Req 8.6, 8.8, 8.9).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

describe('environments store', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loadEnvironments: populates the store and clears any prior load error on success', async () => {
    const envs = [
      { id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' },
      { id: 'e2', name: 'prod', projectId: 'p1', createdAt: '2024-01-02T00:00:00Z' },
    ]
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(envs), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )

    const { environments, environmentsLoadError, loadEnvironments } = await import('./environments')

    await loadEnvironments('p1')

    expect(get(environments)).toEqual(envs)
    expect(get(environmentsLoadError)).toBeNull()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/p1/environments',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('loadEnvironments: on failure sets the load-error state and resets the list to empty', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Server error' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { environments, environmentsLoadError, loadEnvironments } = await import('./environments')

    await loadEnvironments('p1')

    expect(get(environments)).toEqual([])
    expect(get(environmentsLoadError)).toBe('Server error')
  })

  it('createEnvironment: on success appends the returned Environment to the store', async () => {
    const created = { id: 'e3', name: 'staging', projectId: 'p1', createdAt: '2024-01-03T00:00:00Z' }
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify(created), { status: 201, headers: { 'Content-Type': 'application/json' } }),
    )

    const { environments, createEnvironment } = await import('./environments')
    environments.set([{ id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }])

    const result = await createEnvironment('p1', 'staging')

    expect(result).toEqual(created)
    expect(get(environments)).toEqual([
      { id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' },
      created,
    ])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/p1/environments',
      expect.objectContaining({ method: 'POST', credentials: 'include', body: JSON.stringify({ name: 'staging' }) }),
    )
  })

  it('createEnvironment: on failure does not mutate the store and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ field: 'name', message: 'Name already in use' }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { environments, createEnvironment } = await import('./environments')
    const initial = [{ id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }]
    environments.set(initial)

    await expect(createEnvironment('p1', 'dev')).rejects.toMatchObject({
      status: 422,
      field: 'name',
      message: 'Name already in use',
    })
    expect(get(environments)).toEqual(initial)
  })

  it('deleteEnvironment: on success removes the Environment from the store', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))

    const { environments, deleteEnvironment } = await import('./environments')
    environments.set([
      { id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' },
      { id: 'e2', name: 'prod', projectId: 'p1', createdAt: '2024-01-02T00:00:00Z' },
    ])

    await deleteEnvironment('e1')

    expect(get(environments)).toEqual([{ id: 'e2', name: 'prod', projectId: 'p1', createdAt: '2024-01-02T00:00:00Z' }])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/environments/e1',
      expect.objectContaining({ method: 'DELETE', credentials: 'include', body: JSON.stringify({ confirm: true }) }),
    )
  })

  it('deleteEnvironment: on failure leaves the item in place and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Cannot delete environment' }), {
        status: 500,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { environments, deleteEnvironment } = await import('./environments')
    const initial = [{ id: 'e1', name: 'dev', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }]
    environments.set(initial)

    await expect(deleteEnvironment('e1')).rejects.toMatchObject({ status: 500, message: 'Cannot delete environment' })
    expect(get(environments)).toEqual(initial)
  })
})
