// Component tests for OneTimeTokenDisplay (task 21.7, Req 11.1, 11.2,
// 11.3, 11.10).
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import OneTimeTokenDisplay from './OneTimeTokenDisplay.svelte'

describe('OneTimeTokenDisplay', () => {
  afterEach(() => cleanup())

  const TOKEN = 'evt_ab12cdefghijklmnopqrstuvwx'

  // `userEvent.setup()` installs its own `navigator.clipboard` stub, which
  // would overwrite a mock installed beforehand (see EnvironmentDetail.
  // test.ts for the same note) — always call this after `userEvent.setup()`.
  function mockClipboard() {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    return writeText
  }

  // Req 11.1
  it('renders the full token value in a readable/selectable field', () => {
    render(OneTimeTokenDisplay, { token: TOKEN, onDismiss: vi.fn() })

    expect(screen.getByDisplayValue(TOKEN)).toBeInTheDocument()
  })

  // Req 11.2
  it('the Copy button copies the full token value and reports success', async () => {
    const onCopySuccess = vi.fn()
    const user = userEvent.setup()
    const writeText = mockClipboard()

    render(OneTimeTokenDisplay, { token: TOKEN, onDismiss: vi.fn(), onCopySuccess })

    await user.click(screen.getByRole('button', { name: 'Copy' }))

    expect(writeText).toHaveBeenCalledWith(TOKEN)
    expect(onCopySuccess).toHaveBeenCalledTimes(1)
  })

  // Req 11.10
  it('a copy failure shows an error, keeps the display visible, and does not dismiss', async () => {
    const onDismiss = vi.fn()
    const onCopySuccess = vi.fn()
    const user = userEvent.setup()
    const writeText = mockClipboard()
    writeText.mockRejectedValueOnce(new Error('denied'))

    render(OneTimeTokenDisplay, { token: TOKEN, onDismiss, onCopySuccess })

    await user.click(screen.getByRole('button', { name: 'Copy' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/failed to copy/i)
    expect(onDismiss).not.toHaveBeenCalled()
    expect(onCopySuccess).not.toHaveBeenCalled()
    // The value remains visible/selectable as the manual-copy fallback.
    expect(screen.getByDisplayValue(TOKEN)).toBeInTheDocument()
  })

  // Req 11.3
  it('clicking Done calls onDismiss and copying does not auto-dismiss', async () => {
    const onDismiss = vi.fn()
    const user = userEvent.setup()
    mockClipboard()

    render(OneTimeTokenDisplay, { token: TOKEN, onDismiss })

    await user.click(screen.getByRole('button', { name: 'Copy' }))
    expect(onDismiss).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: "Done — I've copied it" }))
    expect(onDismiss).toHaveBeenCalledTimes(1)
  })
})
