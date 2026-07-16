// Component tests for the Toast (task 21.6, Req 10.3).
import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import Toast from './Toast.svelte'

describe('Toast', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('renders nothing when message is null', () => {
    render(Toast, { message: null })

    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('shows the message when set', () => {
    render(Toast, { message: 'Copied to clipboard' })

    expect(screen.getByRole('status')).toHaveTextContent('Copied to clipboard')
  })

  it('remains visible for at least 2 seconds', () => {
    const onDismiss = vi.fn()
    render(Toast, { message: 'Copied to clipboard', onDismiss })

    vi.advanceTimersByTime(1999)

    expect(onDismiss).not.toHaveBeenCalled()
  })

  it('auto-dismisses within 5 seconds by calling onDismiss', () => {
    const onDismiss = vi.fn()
    render(Toast, { message: 'Copied to clipboard', onDismiss })

    vi.advanceTimersByTime(5000)

    expect(onDismiss).toHaveBeenCalledTimes(1)
  })
})
