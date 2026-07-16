<script lang="ts">
  // Single Variable row for EnvironmentDetail (task 21.5, Req 9.1, 9.2, 9.3,
  // 9.6, 9.7, 9.8).
  //
  // - Key is always shown. Value is unmasked directly from `variable.value`
  //   when `secretFlag` is false; when true, it's masked unless the parent
  //   has supplied `revealedValue` (looked up from the `revealedValues`
  //   store for this row's id) — the parent, not this component, owns that
  //   Map so re-masking on reload/navigation (Req 9.4) falls out of the
  //   store being reset rather than any local state here.
  // - The reveal control only appears for a masked Secret_Variable and
  //   delegates the actual request to the parent via `onReveal` (Req 9.2);
  //   `revealError`, also owned by the parent, is displayed inline on
  //   failure without unmasking the row (Req 9.3).
  // - Editing is an inline expandable form. Its Value/Secret_Flag inputs
  //   are local `$state` seeded from the current Variable so a rejected
  //   submit naturally retains whatever the Admin_User typed (Req 9.6) —
  //   the fields are simply never reset except on cancel or a *successful*
  //   `onEdit` call. `onEdit` is expected to reject with the same `ApiError`
  //   the store throws; this component only needs to catch it, keep the
  //   form open, and show the message next to the Value field.
  // - Deletion is only ever *requested* here (`onDelete`); the parent owns
  //   the single shared `ConfirmDialog` instance for the whole list (Req
  //   9.8), so this component intentionally has no dialog of its own.
  // - The Copy control (task 21.6, Req 10.1, 10.4, 10.5) always re-fetches
  //   the decrypted Value via `revealVariable` immediately before copying,
  //   regardless of whether the row is currently masked or revealed, then
  //   attempts `navigator.clipboard.writeText`. A reveal-fetch failure
  //   shows an inline error and never touches the clipboard or the row's
  //   mask state; a clipboard failure shows an inline error and never
  //   falls back to displaying the plaintext as a substitute. On success
  //   it calls `onCopySuccess` so the parent route can trigger its single
  //   shared Toast (Req 10.3) — this component owns no Toast itself.
  import { get } from 'svelte/store'
  import { ApiError } from '../lib/apiClient'
  import { revealVariable, revealedValues as revealedValuesStore, type Variable } from '../stores/variables'

  let {
    variable,
    revealedValue,
    revealError = null,
    onReveal,
    onEdit,
    onDelete,
    onCopySuccess,
  }: {
    variable: Variable
    revealedValue: string | undefined
    revealError?: string | null
    onReveal: () => void
    onEdit: (value: string, secretFlag: boolean) => Promise<void>
    onDelete: () => void
    onCopySuccess: () => void
  } = $props()

  const MASK = '••••••••'

  // Seeded properly by `startEdit` before the form is ever shown; the
  // initial values here are placeholders only (avoids capturing a stale
  // snapshot of the `variable` prop at declaration time).
  let editing = $state(false)
  let editValue = $state('')
  let editSecretFlag = $state(false)
  let editError = $state<string | null>(null)
  let saving = $state(false)

  let copyError = $state<string | null>(null)
  let copying = $state(false)

  const displayedValue = $derived(
    !variable.secretFlag ? variable.value ?? '' : revealedValue !== undefined ? revealedValue : MASK,
  )

  function startEdit() {
    editValue = variable.value ?? revealedValue ?? ''
    editSecretFlag = variable.secretFlag
    editError = null
    editing = true
  }

  function cancelEdit() {
    editing = false
    editError = null
  }

  async function submitEdit(event: SubmitEvent) {
    event.preventDefault()
    if (saving) return
    saving = true
    editError = null
    try {
      await onEdit(editValue, editSecretFlag)
      editing = false
    } catch (err) {
      editError = err instanceof ApiError ? err.message : 'Failed to update variable.'
    } finally {
      saving = false
    }
  }

  async function handleCopy() {
    if (copying) return
    copying = true
    copyError = null
    try {
      await revealVariable(variable.id)
    } catch (err) {
      copyError = err instanceof ApiError ? err.message : 'Failed to retrieve variable value.'
      copying = false
      return
    }

    const freshValue = get(revealedValuesStore).get(variable.id) ?? ''

    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error('Clipboard access is unavailable')
      }
      await navigator.clipboard.writeText(freshValue)
    } catch {
      copyError = 'Failed to copy value to clipboard.'
      copying = false
      return
    }

    copying = false
    onCopySuccess()
  }
</script>

<li class="px-4 py-3">
  <div class="flex items-center justify-between gap-4">
    <div class="min-w-0 flex-1">
      <span class="block truncate font-medium text-gray-900">{variable.key}</span>
      <span class="block truncate font-mono text-sm text-gray-600">{displayedValue}</span>
      {#if revealError}
        <p role="alert" class="mt-1 text-sm text-red-600">{revealError}</p>
      {/if}
      {#if copyError}
        <p role="alert" class="mt-1 text-sm text-red-600">{copyError}</p>
      {/if}
    </div>
    <div class="flex shrink-0 items-center gap-2">
      {#if variable.secretFlag && revealedValue === undefined}
        <button
          type="button"
          aria-label={`Reveal ${variable.key}`}
          class="rounded-md px-2 py-1 text-xs font-medium text-blue-600 hover:bg-blue-50"
          onclick={onReveal}
        >
          Reveal
        </button>
      {/if}
      <button
        type="button"
        aria-label={`Copy ${variable.key}`}
        disabled={copying}
        class="rounded-md px-2 py-1 text-xs font-medium text-gray-600 hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-60"
        onclick={handleCopy}
      >
        Copy
      </button>
      <button
        type="button"
        aria-label={`Edit ${variable.key}`}
        class="rounded-md px-2 py-1 text-xs font-medium text-gray-600 hover:bg-gray-100"
        onclick={startEdit}
      >
        Edit
      </button>
      <button
        type="button"
        aria-label={`Delete ${variable.key}`}
        class="rounded-md px-2 py-1 text-xs font-medium text-red-600 hover:bg-red-50"
        onclick={onDelete}
      >
        Delete
      </button>
    </div>
  </div>

  {#if editing}
    <form class="mt-3 flex flex-wrap items-start gap-3 rounded-md bg-gray-50 p-3" onsubmit={submitEdit}>
      <div class="flex-1">
        <label for={`edit-value-${variable.id}`} class="sr-only">Value</label>
        <input
          id={`edit-value-${variable.id}`}
          type="text"
          bind:value={editValue}
          class={[
            'block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
            editError ? 'border-red-400' : 'border-gray-300',
          ].join(' ')}
        />
        {#if editError}
          <p role="alert" class="mt-1 text-sm text-red-600">{editError}</p>
        {/if}
      </div>
      <label class="flex items-center gap-2 text-sm text-gray-700">
        <input type="checkbox" bind:checked={editSecretFlag} />
        Secret
      </label>
      <div class="flex gap-2">
        <button
          type="submit"
          disabled={saving}
          class="rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button
          type="button"
          class="rounded-md border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-100"
          onclick={cancelEdit}
        >
          Cancel
        </button>
      </div>
    </form>
  {/if}
</li>
