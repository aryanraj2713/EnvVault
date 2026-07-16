// Component tests for the ProjectDetail route (task 21.4, Req 8.6, 8.8,
// 8.9).
//
// Mocks `fetch` at the network level so this exercises the real
// environments store the same way `environments.test.ts` does, while
// verifying the component's own behavior: loading on mount, the
// empty-state / load-failure branches, wiring the create form to
// field-level errors, and the delete confirmation flow.
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import ProjectDetail from './ProjectDetail.svelte'
import { environments, environmentsLoadError } from '../stores/environments'

describe('ProjectDetail route', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    environments.set([])
    environmentsLoadError.set(null)
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    environments.set([])
    environmentsLoadError.set(null)
  })

  it('loads and renders Environments for the selected Project on mount', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          { id: 'e1', name: 'staging', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' },
          { id: 'e2', name: 'production', projectId: 'p1', createdAt: '2024-01-02T00:00:00Z' },
        ]),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    render(ProjectDetail, { params: { projectId: 'p1' } })

    expect(await screen.findByText('staging')).toBeInTheDocument()
    expect(screen.getByText('production')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects/p1/environments',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('shows an empty-state message when the Project has no Environments', async () => {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))

    render(ProjectDetail, { params: { projectId: 'p1' } })

    expect(await screen.findByText('No environments yet. Create one below to get started.')).toBeInTheDocument()
  })

  it('shows a load-failure error message when the Environment list fails to load', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Project not found' }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    )

    render(ProjectDetail, { params: { projectId: 'p1' } })

    expect(await screen.findByText('Project not found')).toBeInTheDocument()
    expect(screen.queryByText('No environments yet. Create one below to get started.')).not.toBeInTheDocument()
  })

  it('creating an Environment with a valid name adds it to the list and clears the input', async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: 'e3', name: 'dev', projectId: 'p1', createdAt: '2024-01-03T00:00:00Z' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectDetail, { params: { projectId: 'p1' } })
    await screen.findByText('No environments yet. Create one below to get started.')

    const input = screen.getByPlaceholderText('New environment name')
    await user.type(input, 'dev')
    await user.click(screen.getByRole('button', { name: 'Create environment' }))

    expect(await screen.findByText('dev')).toBeInTheDocument()
    expect(input).toHaveValue('')
  })

  it('creating an Environment with a duplicate name shows the error next to the name field without adding it to the list', async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ field: 'name', message: 'Environment name already exists' }), {
          status: 422,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectDetail, { params: { projectId: 'p1' } })
    await screen.findByText('No environments yet. Create one below to get started.')

    const input = screen.getByPlaceholderText('New environment name')
    await user.type(input, 'duplicate')
    await user.click(screen.getByRole('button', { name: 'Create environment' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Environment name already exists')
    expect(screen.queryByText('duplicate')).not.toBeInTheDocument()
    expect(screen.getByText('No environments yet. Create one below to get started.')).toBeInTheDocument()
  })

  it('confirming deletion removes the Environment from the list', async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify([{ id: 'e1', name: 'staging', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    const user = userEvent.setup()

    render(ProjectDetail, { params: { projectId: 'p1' } })
    await screen.findByText('staging')

    await user.click(screen.getByRole('button', { name: 'Delete staging' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    await waitFor(() => expect(screen.queryByText('staging')).not.toBeInTheDocument())
    expect(screen.getByText('No environments yet. Create one below to get started.')).toBeInTheDocument()
  })

  it('a rejected deletion leaves the Environment in the list and shows an error message', async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify([{ id: 'e1', name: 'staging', projectId: 'p1', createdAt: '2024-01-01T00:00:00Z' }]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ message: 'Environment not found' }), {
          status: 404,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectDetail, { params: { projectId: 'p1' } })
    await screen.findByText('staging')

    await user.click(screen.getByRole('button', { name: 'Delete staging' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    expect(await screen.findByText('Environment not found')).toBeInTheDocument()
    expect(screen.getByText('staging')).toBeInTheDocument()
  })
})
