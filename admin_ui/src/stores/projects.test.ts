// Unit tests for the projects store (Req 8.1, 8.2, 8.4, 8.7).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { get } from 'svelte/store'

describe('projects store', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    vi.resetModules()
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loadProjects: populates the store from the Admin_API response', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          { id: '1', name: 'alpha', environment_count: 2, created_at: '2024-01-01T00:00:00Z' },
          { id: '2', name: 'beta', environment_count: 0, created_at: '2024-01-02T00:00:00Z' },
        ]),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    const { projects, loadProjects } = await import('./projects')

    await loadProjects()

    expect(get(projects)).toEqual([
      { id: '1', name: 'alpha', environmentCount: 2, createdAt: '2024-01-01T00:00:00Z' },
      { id: '2', name: 'beta', environmentCount: 0, createdAt: '2024-01-02T00:00:00Z' },
    ])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('createProject: on success appends the new Project to the store and returns it', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ id: '3', name: 'gamma', environment_count: 0, created_at: '2024-01-03T00:00:00Z' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { projects, createProject } = await import('./projects')

    const result = await createProject('gamma')

    expect(result).toEqual({ id: '3', name: 'gamma', environmentCount: 0, createdAt: '2024-01-03T00:00:00Z' })
    expect(get(projects)).toEqual([{ id: '3', name: 'gamma', environmentCount: 0, createdAt: '2024-01-03T00:00:00Z' }])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects',
      expect.objectContaining({ method: 'POST', credentials: 'include', body: JSON.stringify({ name: 'gamma' }) }),
    )
  })

  it('createProject: on failure leaves the store untouched and rethrows the field-level ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ field: 'name', message: 'Project name already exists' }), {
        status: 422,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { projects, createProject } = await import('./projects')

    await expect(createProject('duplicate')).rejects.toMatchObject({
      status: 422,
      field: 'name',
      message: 'Project name already exists',
    })
    expect(get(projects)).toEqual([])
  })

  it('deleteProject: on success removes the Project from the store', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))

    const { projects, deleteProject } = await import('./projects')
    projects.set([
      { id: '1', name: 'alpha', environmentCount: 0, createdAt: '2024-01-01T00:00:00Z' },
      { id: '2', name: 'beta', environmentCount: 0, createdAt: '2024-01-02T00:00:00Z' },
    ])

    await deleteProject('1')

    expect(get(projects)).toEqual([{ id: '2', name: 'beta', environmentCount: 0, createdAt: '2024-01-02T00:00:00Z' }])
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/1',
      expect.objectContaining({ method: 'DELETE', credentials: 'include', body: JSON.stringify({ confirm: true }) }),
    )
  })

  it('deleteProject: on failure retains the Project in the store and rethrows the ApiError', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Project not found' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    const { projects, deleteProject } = await import('./projects')
    const initial = [{ id: '1', name: 'alpha', environmentCount: 0, createdAt: '2024-01-01T00:00:00Z' }]
    projects.set(initial)

    await expect(deleteProject('1')).rejects.toMatchObject({ status: 404, message: 'Project not found' })
    expect(get(projects)).toEqual(initial)
  })
})
