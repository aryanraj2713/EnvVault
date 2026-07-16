// Component tests for the reusable ConfirmDialog (Req 8.3, 9.8, 11.6).
import '@testing-library/jest-dom/vitest'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/svelte'
import userEvent from '@testing-library/user-event'
import ConfirmDialog from './ConfirmDialog.svelte'

describe('ConfirmDialog', () => {
  afterEach(() => cleanup())

  it('does not render the dialog when closed', () => {
    render(ConfirmDialog, {
      open: false,
      title: 'Delete Project',
      message: 'This cannot be undone.',
      onConfirm: vi.fn(),
      onCancel: vi.fn(),
    })

    expect(screen.queryByText('Delete Project')).not.toBeInTheDocument()
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  it('renders the title and message when open', () => {
    render(ConfirmDialog, {
      open: true,
      title: 'Delete Project',
      message: 'This cannot be undone.',
      onConfirm: vi.fn(),
      onCancel: vi.fn(),
    })

    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    expect(screen.getByText('Delete Project')).toBeInTheDocument()
    expect(screen.getByText('This cannot be undone.')).toBeInTheDocument()
  })

  it('calls onConfirm when the confirm button is clicked', async () => {
    const onConfirm = vi.fn()
    const user = userEvent.setup()
    render(ConfirmDialog, {
      open: true,
      title: 'Delete Project',
      message: 'This cannot be undone.',
      onConfirm,
      onCancel: vi.fn(),
    })

    await user.click(screen.getByRole('button', { name: 'Delete' }))

    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('calls onCancel when the cancel button is clicked', async () => {
    const onCancel = vi.fn()
    const user = userEvent.setup()
    render(ConfirmDialog, {
      open: true,
      title: 'Delete Project',
      message: 'This cannot be undone.',
      onConfirm: vi.fn(),
      onCancel,
    })

    await user.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('calls onCancel when Escape is pressed', async () => {
    const onCancel = vi.fn()
    const user = userEvent.setup()
    render(ConfirmDialog, {
      open: true,
      title: 'Delete Project',
      message: 'This cannot be undone.',
      onConfirm: vi.fn(),
      onCancel,
    })

    await user.keyboard('{Escape}')

    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it('supports custom confirm/cancel labels', () => {
    render(ConfirmDialog, {
      open: true,
      title: 'Revoke API_Token',
      message: 'This token will stop working immediately.',
      confirmLabel: 'Revoke',
      cancelLabel: 'Keep it',
      onConfirm: vi.fn(),
      onCancel: vi.fn(),
    })

    expect(screen.getByRole('button', { name: 'Revoke' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Keep it' })).toBeInTheDocument()
  })
})
