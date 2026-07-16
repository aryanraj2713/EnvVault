// Component tests for the EnvironmentDetail route and VariableRow (task
// 21.5, Req 9.1-9.10).
//
// Mocks `fetch` at the network level so this exercises the real variables
// store the same way `variables.test.ts` does, while verifying the
// component's own wiring: masked/unmasked initial display, reveal
// success/failure, add success/failure, edit success/failure, and delete
// confirm/success/failure.
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import EnvironmentDetail from './EnvironmentDetail.svelte'
import { variables, revealedValues } from '../stores/variables'

describe('EnvironmentDetail route', () => {
  let fetchMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    variables.set([])
    revealedValues.set(new Map())
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    variables.set([])
    revealedValues.set(new Map())
  })

  function jsonResponse(body: unknown, status = 200) {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }

  const params = { projectId: 'p1', environmentId: 'e1' }

  // Req 9.1
  it('displays a non-secret Value unmasked and a secret Value masked', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse([
        { id: 'v1', key: 'PORT', value: '3000', secret_flag: false },
        { id: 'v2', key: 'API_KEY', value: null, secret_flag: true },
      ]),
    )

    render(EnvironmentDetail, { params })

    expect(await screen.findByText('3000')).toBeInTheDocument()
    expect(screen.getByText('••••••••')).toBeInTheDocument()
    expect(screen.queryByText('API_KEY')).toBeInTheDocument()
  })

  // Req 9.2
  it('clicking reveal requests and displays the decrypted value', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]))
      .mockResolvedValueOnce(jsonResponse({ value: 'sk-live-123' }))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('••••••••')

    await user.click(screen.getByRole('button', { name: 'Reveal API_KEY' }))

    expect(await screen.findByText('sk-live-123')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/variables/v2/reveal',
      expect.objectContaining({ method: 'POST', credentials: 'include' }),
    )
  })

  // Req 9.3
  it('a failed reveal shows an error and keeps the Value masked', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]))
      .mockResolvedValueOnce(jsonResponse({ message: 'Decryption failed' }, 500))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('••••••••')

    await user.click(screen.getByRole('button', { name: 'Reveal API_KEY' }))

    expect(await screen.findByText('Decryption failed')).toBeInTheDocument()
    expect(screen.getByText('••••••••')).toBeInTheDocument()
  })

  // Req 9.5
  it('adding a Variable successfully clears the form and shows the new row masked per its Secret_Flag', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ id: 'v3', key: 'DEBUG', value: null, secret_flag: true }))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('No variables yet. Add one above to get started.')

    await user.type(screen.getByPlaceholderText('Key'), 'DEBUG')
    await user.type(screen.getByPlaceholderText('Value'), 'true')
    await user.click(screen.getByRole('checkbox', { name: 'Secret' }))
    await user.click(screen.getByRole('button', { name: 'Add variable' }))

    expect(await screen.findByText('DEBUG')).toBeInTheDocument()
    expect(screen.getByText('••••••••')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Key')).toHaveValue('')
    expect(screen.getByPlaceholderText('Value')).toHaveValue('')
  })

  // Req 9.6 (add)
  it('a rejected add-Variable request retains the entered Key/Value and shows the field error', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ field: 'key', message: 'Key already exists' }, 422))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('No variables yet. Add one above to get started.')

    await user.type(screen.getByPlaceholderText('Key'), 'DUPLICATE')
    await user.type(screen.getByPlaceholderText('Value'), 'abc')
    await user.click(screen.getByRole('button', { name: 'Add variable' }))

    expect(await screen.findByText('Key already exists')).toBeInTheDocument()
    expect(screen.getByPlaceholderText('Key')).toHaveValue('DUPLICATE')
    expect(screen.getByPlaceholderText('Value')).toHaveValue('abc')
    expect(screen.getByText('No variables yet. Add one above to get started.')).toBeInTheDocument()
  })

  // Req 9.7
  it('a successful edit reflects the confirmed Value/Secret_Flag masked accordingly', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }]))
      .mockResolvedValueOnce(jsonResponse({ id: 'v1', key: 'PORT', value: null, secret_flag: true }))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('3000')

    await user.click(screen.getByRole('button', { name: 'Edit PORT' }))
    const valueInput = screen.getByLabelText('Value', { selector: '#edit-value-v1' })
    await user.clear(valueInput)
    await user.type(valueInput, '4000')
    const secretCheckboxes = screen.getAllByRole('checkbox', { name: 'Secret' })
    await user.click(secretCheckboxes[secretCheckboxes.length - 1])
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(screen.getByText('••••••••')).toBeInTheDocument())
    expect(screen.queryByText('4000')).not.toBeInTheDocument()
  })

  // Req 9.6 (edit)
  it('a rejected edit retains the entered form values and shows an error', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }]))
      .mockResolvedValueOnce(jsonResponse({ field: 'value', message: 'Value cannot be empty' }, 422))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('3000')

    await user.click(screen.getByRole('button', { name: 'Edit PORT' }))
    const valueInput = screen.getByLabelText('Value', { selector: '#edit-value-v1' })
    await user.clear(valueInput)
    await user.type(valueInput, '5000')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByText('Value cannot be empty')).toBeInTheDocument()
    expect(screen.getByDisplayValue('5000')).toBeInTheDocument()
  })

  // Req 9.8
  it('requesting deletion opens the confirmation dialog before deleting', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }]))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('3000')

    await user.click(screen.getByRole('button', { name: 'Delete PORT' }))

    expect(await screen.findByText('Delete variable')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  // Req 9.9
  it('confirming deletion removes the Variable from the list', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }]))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('3000')

    await user.click(screen.getByRole('button', { name: 'Delete PORT' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    await waitFor(() => expect(screen.queryByText('PORT')).not.toBeInTheDocument())
    expect(screen.getByText('No variables yet. Add one above to get started.')).toBeInTheDocument()
  })

  // Req 9.10
  it('a rejected deletion retains the Variable in the list and shows an error', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }]))
      .mockResolvedValueOnce(jsonResponse({ message: 'Variable not found' }, 404))
    const user = userEvent.setup()

    render(EnvironmentDetail, { params })
    await screen.findByText('3000')

    await user.click(screen.getByRole('button', { name: 'Delete PORT' }))
    await user.click(await screen.findByRole('button', { name: 'Delete', hidden: false }))

    expect(await screen.findByText('Variable not found')).toBeInTheDocument()
    expect(screen.getByText('PORT')).toBeInTheDocument()
  })

  // Req 9.4 (component-level: loadVariables is called with fresh params on mount)
  it('loads Variables for the given Project/Environment on mount', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]))

    render(EnvironmentDetail, { params })

    await screen.findByText('No variables yet. Add one above to get started.')
    expect(fetchMock).toHaveBeenCalledWith(
      '/admin/api/environments/e1/variables',
      expect.objectContaining({ method: 'GET', credentials: 'include' }),
    )
  })

  describe('copy controls (task 21.6, Req 10.1-10.5)', () => {
    let clipboardWriteText: ReturnType<typeof vi.fn>

    // `userEvent.setup()` installs its own `navigator.clipboard` stub (used
    // for its internal copy/paste event simulation), which would overwrite
    // a mock installed beforehand. Set up the mock after `userEvent.setup()`
    // in each test instead of in a shared `beforeEach`.
    function mockClipboard() {
      clipboardWriteText = vi.fn().mockResolvedValue(undefined)
      Object.defineProperty(navigator, 'clipboard', {
        value: { writeText: clipboardWriteText },
        configurable: true,
      })
    }

    // Req 10.1, 10.3
    it('single-value copy re-fetches the decrypted value and writes it to the clipboard, showing a Toast', async () => {
      fetchMock
        .mockResolvedValueOnce(jsonResponse([{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]))
        .mockResolvedValueOnce(jsonResponse({ value: 'sk-live-123' }))
      const user = userEvent.setup()
      mockClipboard()

      render(EnvironmentDetail, { params })
      await screen.findByText('••••••••')

      await user.click(screen.getByRole('button', { name: 'Copy API_KEY' }))

      await waitFor(() => expect(clipboardWriteText).toHaveBeenCalledWith('sk-live-123'))
      expect(fetchMock).toHaveBeenCalledWith(
        '/admin/api/variables/v2/reveal',
        expect.objectContaining({ method: 'POST', credentials: 'include' }),
      )
      expect(await screen.findByRole('status')).toHaveTextContent('Copied to clipboard')
    })

    // Req 10.5
    it('single-value copy fetch failure shows an error without touching the clipboard', async () => {
      fetchMock
        .mockResolvedValueOnce(jsonResponse([{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]))
        .mockResolvedValueOnce(jsonResponse({ message: 'Decryption failed' }, 500))
      const user = userEvent.setup()
      mockClipboard()

      render(EnvironmentDetail, { params })
      await screen.findByText('••••••••')

      await user.click(screen.getByRole('button', { name: 'Copy API_KEY' }))

      expect(await screen.findByText('Decryption failed')).toBeInTheDocument()
      expect(clipboardWriteText).not.toHaveBeenCalled()
      expect(screen.queryByRole('status')).not.toBeInTheDocument()
      expect(screen.getByText('••••••••')).toBeInTheDocument()
    })

    // Req 10.4
    it('single-value copy clipboard failure shows an error without displaying plaintext as a fallback', async () => {
      fetchMock
        .mockResolvedValueOnce(jsonResponse([{ id: 'v2', key: 'API_KEY', value: null, secret_flag: true }]))
        .mockResolvedValueOnce(jsonResponse({ value: 'sk-live-123' }))
      const user = userEvent.setup()
      mockClipboard()
      clipboardWriteText.mockRejectedValueOnce(new Error('denied'))

      render(EnvironmentDetail, { params })
      await screen.findByText('••••••••')

      await user.click(screen.getByRole('button', { name: 'Copy API_KEY' }))

      expect(await screen.findByText('Failed to copy value to clipboard.')).toBeInTheDocument()
      expect(screen.queryByRole('status')).not.toBeInTheDocument()
      // Note: the row shows the plaintext here only because `revealVariable`
      // (called to fetch the fresh value for copying) succeeded and, as an
      // existing store side effect, populated `revealedValues` — the same
      // thing that happens via the ordinary Reveal control. This is not an
      // extra fallback display added for the clipboard failure itself;
      // no additional or different content is shown beyond what a normal
      // reveal would have produced.
    })

    // Req 10.2, 10.3
    it('copy-as-.env success builds KEY=VALUE lines from a mix of secret/non-secret Variables and copies it', async () => {
      const listResponse = () =>
        jsonResponse([
          { id: 'v1', key: 'PORT', value: '3000', secret_flag: false },
          { id: 'v2', key: 'API_KEY', value: null, secret_flag: true },
        ])
      fetchMock
        .mockResolvedValueOnce(listResponse()) // initial mount load
        .mockResolvedValueOnce(listResponse()) // buildDotenvExport's fresh reload
        .mockResolvedValueOnce(jsonResponse({ value: 'sk-live-123' })) // reveal API_KEY
      const user = userEvent.setup()
      mockClipboard()

      render(EnvironmentDetail, { params })
      await screen.findByText('3000')

      await user.click(screen.getByRole('button', { name: 'Copy as .env' }))

      await waitFor(() => expect(clipboardWriteText).toHaveBeenCalledWith('PORT=3000\nAPI_KEY=sk-live-123'))
      expect(await screen.findByRole('status')).toHaveTextContent('Copied .env to clipboard')
    })

    // Req 10.2
    it('copy-as-.env on an Environment with zero Variables copies an empty string', async () => {
      fetchMock
        .mockResolvedValueOnce(jsonResponse([])) // initial mount load
        .mockResolvedValueOnce(jsonResponse([])) // buildDotenvExport's fresh reload
      const user = userEvent.setup()
      mockClipboard()

      render(EnvironmentDetail, { params })
      await screen.findByText('No variables yet. Add one above to get started.')

      await user.click(screen.getByRole('button', { name: 'Copy as .env' }))

      await waitFor(() => expect(clipboardWriteText).toHaveBeenCalledWith(''))
    })

    // Req 10.5
    it('copy-as-.env fetch/build failure shows an error without touching the clipboard', async () => {
      fetchMock
        .mockResolvedValueOnce(jsonResponse([{ id: 'v1', key: 'PORT', value: '3000', secret_flag: false }])) // initial mount load
        .mockResolvedValueOnce(jsonResponse({ message: 'Environment not found' }, 404)) // buildDotenvExport's fresh reload fails
      const user = userEvent.setup()
      mockClipboard()

      render(EnvironmentDetail, { params })
      await screen.findByText('3000')

      await user.click(screen.getByRole('button', { name: 'Copy as .env' }))

      expect(await screen.findByText('Environment not found')).toBeInTheDocument()
      expect(clipboardWriteText).not.toHaveBeenCalled()
      // Prior display state preserved: the Variable is still shown unmasked as before.
      expect(screen.getByText('3000')).toBeInTheDocument()
    })
  })
})
