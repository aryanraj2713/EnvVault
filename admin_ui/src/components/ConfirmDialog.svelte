<script lang="ts">
  // Reusable confirm-before-destructive-action prompt (task 21.1).
  // Used by Project/Environment/Variable deletion and API_Token revocation
  // (Req 8.3, 9.8, 11.6). Renders nothing while `open` is false; the parent
  // owns the boolean so it can be reused for any destructive action.
  import { tick } from 'svelte'

  let {
    open,
    title,
    message,
    confirmLabel = 'Delete',
    cancelLabel = 'Cancel',
    onConfirm,
    onCancel,
  }: {
    open: boolean
    title: string
    message: string
    confirmLabel?: string
    cancelLabel?: string
    onConfirm: () => void
    onCancel: () => void
  } = $props()

  let confirmButton: HTMLButtonElement | undefined = $state()

  // Move focus to the confirm button whenever the dialog opens, so keyboard
  // users land somewhere sensible immediately (basic a11y for a destructive
  // action prompt).
  $effect(() => {
    if (open) {
      tick().then(() => confirmButton?.focus())
    }
  })

  function handleKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') {
      event.preventDefault()
      onCancel()
    }
  }
</script>

{#if open}
  <div
    class="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
    role="presentation"
    onkeydown={handleKeydown}
  >
    <div
      class="w-full max-w-sm rounded-lg bg-white p-6 shadow-xl"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="confirm-dialog-title"
      aria-describedby="confirm-dialog-message"
    >
      <h2 id="confirm-dialog-title" class="text-lg font-semibold text-gray-900">{title}</h2>
      <p id="confirm-dialog-message" class="mt-2 text-sm text-gray-600">{message}</p>
      <div class="mt-6 flex justify-end gap-3">
        <button
          type="button"
          class="rounded-md border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
          onclick={onCancel}
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          bind:this={confirmButton}
          class="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700"
          onclick={onConfirm}
        >
          {confirmLabel}
        </button>
      </div>
    </div>
  </div>
{/if}
