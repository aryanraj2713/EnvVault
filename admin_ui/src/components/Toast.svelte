<script lang="ts">
  // Minimal toast/snackbar for copy-success and copy-error confirmations
  // (task 21.6, Req 10.3: "remaining visible for at least 2 seconds and
  // auto-dismissed within 5 seconds").
  //
  // - Fully controlled by the parent: `message` is shown whenever it is
  //   non-null, and `onDismiss` is called after a fixed delay within the
  //   2-5s window so the parent can clear its own `message` state (kept
  //   as a single source of truth, matching the callback-prop pattern
  //   used elsewhere in this codebase rather than internal open/close
  //   state).
  // - A single shared instance is meant to be mounted once per route
  //   (e.g. EnvironmentDetail) and reused by every row/action that needs
  //   to show a toast, rather than one instance per row.
  let {
    message,
    duration = 3000,
    onDismiss,
  }: {
    message: string | null
    duration?: number
    onDismiss?: () => void
  } = $props()

  $effect(() => {
    if (message === null) return

    const timeoutId = setTimeout(() => {
      onDismiss?.()
    }, duration)

    return () => clearTimeout(timeoutId)
  })
</script>

{#if message !== null}
  <div
    role="status"
    aria-live="polite"
    class="fixed bottom-4 left-1/2 z-50 -translate-x-1/2 rounded-md bg-gray-900 px-4 py-2 text-sm font-medium text-white shadow-lg"
  >
    {message}
  </div>
{/if}
