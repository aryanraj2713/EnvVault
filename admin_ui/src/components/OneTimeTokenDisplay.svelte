<script lang="ts">
  // One-time API_Token value display (task 21.7, Req 11.1, 11.2, 11.3, 11.10).
  //
  // - Renders the full token value in a readonly, selectable input so a
  //   manual-select-to-copy fallback is always available, independent of
  //   whether the Copy button itself works (Req 11.10).
  // - Copy and Dismiss are two distinct, explicit actions. Req 11.1's "until
  //   the Admin_User explicitly dismisses it or confirms it has been
  //   copied" is read literally here: copying does not itself dismiss the
  //   display, since an Admin_User might copy more than once, or want to
  //   look at the value again before dismissing. Only calling `onDismiss`
  //   — which the parent wires to stop rendering this component entirely —
  //   disables further copying and prevents redisplay (Req 11.3); this
  //   component has no internal "hide" state of its own.
  // - A copy failure (Req 11.10) shows an inline error, calls neither
  //   `onDismiss` nor `onCopySuccess`, and leaves the token value rendered
  //   and selectable exactly as before — that visible, readonly input IS
  //   the "manually select to copy" fallback, so no extra UI is added
  //   beyond a short hint.
  // - `onCopySuccess` is an optional callback (mirroring `VariableRow`'s
  //   `onCopySuccess` prop, task 21.6) so the parent route can trigger its
  //   own shared Toast on success rather than this component owning one.
  let {
    token,
    onDismiss,
    onCopySuccess,
  }: {
    token: string
    onDismiss: () => void
    onCopySuccess?: () => void
  } = $props()

  let copyError = $state<string | null>(null)
  let copying = $state(false)
  let inputEl: HTMLInputElement | undefined = $state()

  function selectAll() {
    inputEl?.select()
  }

  async function handleCopy() {
    if (copying) return
    copying = true
    copyError = null
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error('Clipboard access is unavailable')
      }
      await navigator.clipboard.writeText(token)
    } catch {
      copyError = 'Failed to copy token to clipboard. Select the value above to copy it manually.'
      copying = false
      return
    }
    copying = false
    onCopySuccess?.()
  }
</script>

<div
  role="region"
  aria-label="New API token"
  class="rounded-md border border-amber-300 bg-amber-50 p-4"
>
  <p class="text-sm font-medium text-amber-900">Copy this token now. You won't be able to see it again.</p>

  <div class="mt-2 flex items-center gap-2">
    <label for="one-time-token-value" class="sr-only">API token value</label>
    <input
      id="one-time-token-value"
      bind:this={inputEl}
      type="text"
      readonly
      value={token}
      onclick={selectAll}
      onfocus={selectAll}
      class="block w-full flex-1 rounded-md border border-gray-300 bg-white px-3 py-2 font-mono text-sm text-gray-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
    />
    <button
      type="button"
      disabled={copying}
      class="shrink-0 rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
      onclick={handleCopy}
    >
      Copy
    </button>
  </div>

  {#if copyError}
    <p role="alert" class="mt-2 text-sm text-red-600">{copyError}</p>
  {/if}

  <div class="mt-3 flex justify-end">
    <button
      type="button"
      class="rounded-md border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
      onclick={onDismiss}
    >
      Done — I've copied it
    </button>
  </div>
</div>
