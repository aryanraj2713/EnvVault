// Component tests for the ProjectList route (task 21.3, Req 8.1, 8.2, 8.3,
// 8.4, 8.7).
//
// Mocks `fetch` at the network level (rather than mocking the projects
// store) so this exercises the real store exports the same way
// `projects.test.ts` does, while verifying the component's own behavior:
// loading on mount, wiring the create form to field-level errors, and
// guarding delete with `ConfirmDialog` including rollback-free error
// display on a rejected deletion.
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import ProjectList from './ProjectList.svelte'
import { projects } from '../stores/projects'

describe('ProjectList route', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    projects.set([])
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    projects.set([])
  })

  it('loads and renders Projects on mount', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          { id: '1', name: 'alpha', environment_count: 2, created_at: '2024-01-01T00:00:00Z' },
          { id: '2', name: 'beta', environment_count: 0, created_at: '2024-01-02T00:00:00Z' },
        ]),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )

    render(ProjectList)

    expect(await screen.findByText('alpha')).toBeInTheDocument()
    expect(screen.getByText('beta')).toBeInTheDocument()
    expect(screen.getByText('2 environments')).toBeInTheDocument()
    expect(screen.getByText('0 environments')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/projects',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  it('creating a Project with a valid name adds it to the list and clears the input', async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: '3', name: 'gamma', environment_count: 0, created_at: '2024-01-03T00:00:00Z' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectList)
    await screen.findByText('No projects yet. Create one above to get started.')

    const input = screen.getByPlaceholderText('New project name')
    await user.type(input, 'gamma')
    await user.click(screen.getByRole('button', { name: 'Create project' }))

    expect(await screen.findByText('gamma')).toBeInTheDocument()
    expect(input).toHaveValue('')
  })

  it('creating a Project with a duplicate name shows the error next to the name field without adding it to the list', async () => {
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ field: 'name', message: 'Project name already exists' }), {
          status: 422,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectList)
    await screen.findByText('No projects yet. Create one above to get started.')

    const input = screen.getByPlaceholderText('New project name')
    await user.type(input, 'duplicate')
    await user.click(screen.getByRole('button', { name: 'Create project' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Project name already exists')
    expect(screen.queryByText('duplicate')).not.toBeInTheDocument()
    expect(screen.getByText('No projects yet. Create one above to get started.')).toBeInTheDocument()
  })

  it('clicking delete opens the ConfirmDialog with the Project name in the message', async () => {
    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify([{ id: '1', name: 'alpha', environment_count: 0, created_at: '2024-01-01T00:00:00Z' }]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    const user = userEvent.setup()

    render(ProjectList)
    await screen.findByText('alpha')

    await user.click(screen.getByRole('button', { name: 'Delete alpha' }))

    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('alpha')
  })

  it('confirming deletion removes the Project from the list', async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify([{ id: '1', name: 'alpha', environment_count: 0, created_at: '2024-01-01T00:00:00Z' }]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    const user = userEvent.setup()

    render(ProjectList)
    await screen.findByText('alpha')

    await user.click(screen.getByRole('button', { name: 'Delete alpha' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    await waitFor(() => expect(screen.queryByText('alpha')).not.toBeInTheDocument())
    expect(screen.getByText('No projects yet. Create one above to get started.')).toBeInTheDocument()
  })

  it('a rejected deletion leaves the Project in the list and shows an error message', async () => {
    fetchMock
      .mockResolvedValueOnce(
        new Response(JSON.stringify([{ id: '1', name: 'alpha', environment_count: 0, created_at: '2024-01-01T00:00:00Z' }]), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ message: 'Project not found' }), {
          status: 404,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
    const user = userEvent.setup()

    render(ProjectList)
    await screen.findByText('alpha')

    await user.click(screen.getByRole('button', { name: 'Delete alpha' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    expect(await screen.findByText('Project not found')).toBeInTheDocument()
    expect(screen.getByText('alpha')).toBeInTheDocument()
  })
})
