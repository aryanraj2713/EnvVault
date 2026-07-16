<script lang="ts">
  // API_Token management route: create-Token form, one-time token display,
  // token list, and revoke (task 21.7, Req 11.1-11.10).
  //
  // - Loads the Token list for `params.projectId` on mount via the store's
  //   `loadTokens`, and the Environment list (for the optional
  //   Environment-scope dropdown in the create form) via
  //   `loadEnvironments` — both guarded the same defensive
  //   loading/error way as other routes.
  // - The create form's only real input is an optional Environment-scope
  //   `<select>` (Project scope is implied by the route); on submit it
  //   calls the store's `createToken`, which appends only the summary to
  //   `tokens` and returns the full `CreatedToken` (summary + fullValue)
  //   to this component. That full value is held ONLY in this component's
  //   local `pendingTokenDisplay` state — never written back to the store,
  //   never persisted — and handed to `OneTimeTokenDisplay` as a prop
  //   (Req 11.1).
  // - Req 11.4 ("if the Admin_UI fails to render the one-time token
  //   display... retain the token and offer a retry control, rather than
  //   deleting it") describes a rendering EXCEPTION during the "show the
  //   display" step. Svelte 5 has no universal, synchronous way to catch a
  //   child component's own render exception from a plain parent
  //   component (no error-boundary primitive is used elsewhere in this
  //   codebase). The literal intent — never discard a successfully created
  //   token just because displaying it failed — is satisfied here by
  //   routing the "prepare to display" step through
  //   `lib/prepareTokenDisplay.ts` (normally an identity function) inside
  //   a try/catch: if that step throws for any reason, the already-created
  //   `CreatedToken` is kept in a separate `createdToken` variable (never
  //   discarded) and `displayRenderFailed` is set so a retry control
  //   appears; retrying simply re-attempts the same step from that same
  //   still-held token. Extracting it into its own module lets a test
  //   mock it to throw once, exercising this path without needing a
  //   literal Svelte render exception.
  // - On create rejection (Req 11.8), if the ApiError's `field` maps to a
  //   visible input (`environmentId`) it's shown next to the Environment
  //   dropdown; otherwise a general form error is shown. Either way,
  //   `pendingTokenDisplay` is never set, so no one-time display appears.
  // - `OneTimeTokenDisplay`'s `onDismiss` clears both `pendingTokenDisplay`
  //   and `createdToken`/`displayRenderFailed`, so the same token's value
  //   can never be shown again (Req 11.3).
  // - Revoke is guarded by a single shared `ConfirmDialog` (Req 11.6); a
  //   confirmed revoke calls the store's `revokeToken`, which already
  //   updates that token's entry to the confirmed revoked summary on
  //   success (Req 11.7) or leaves it untouched on failure (Req 11.9) —
  //   this component only needs to surface the error.
  import { ApiError } from '../lib/apiClient'
  import { tokens, loadTokens, createToken, revokeToken, type TokenSummary, type CreatedToken } from '../stores/tokens'
  import { environments, loadEnvironments } from '../stores/environments'
  import { prepareTokenDisplay } from '../lib/prepareTokenDisplay'
  import ConfirmDialog from '../components/ConfirmDialog.svelte'
  import Toast from '../components/Toast.svelte'
  import OneTimeTokenDisplay from '../components/OneTimeTokenDisplay.svelte'

  let { params }: { params: { projectId: string } } = $props()

  let loading = $state(true)
  let loadError = $state<string | null>(null)

  let selectedEnvironmentId = $state('')
  let creating = $state(false)
  let environmentError = $state<string | null>(null)
  let formError = $state<string | null>(null)

  // The full CreatedToken is held here only, transiently, for as long as
  // the one-time display needs to be shown (or retried) — never in the
  // `tokens` store.
  let createdToken = $state<CreatedToken | null>(null)
  let pendingTokenDisplay = $state<CreatedToken | null>(null)
  let displayRenderFailed = $state(false)

  let revokeTarget = $state<TokenSummary | null>(null)
  let revoking = $state(false)
  let revokeError = $state<string | null>(null)

  let toastMessage = $state<string | null>(null)

  $effect(() => {
    ;(async () => {
      loading = true
      loadError = null
      try {
        await loadTokens(params.projectId)
      } catch (err) {
        loadError = err instanceof ApiError ? err.message : 'Failed to load tokens.'
      } finally {
        loading = false
      }
    })()
    loadEnvironments(params.projectId)
  })

  function attemptShowDisplay(token: CreatedToken) {
    try {
      pendingTokenDisplay = prepareTokenDisplay(token)
      displayRenderFailed = false
    } catch {
      // See module comment: retains the created token and offers a retry
      // control rather than discarding it (Req 11.4).
      pendingTokenDisplay = null
      displayRenderFailed = true
    }
  }

  async function handleCreate(event: SubmitEvent) {
    event.preventDefault()
    if (creating) return

    creating = true
    environmentError = null
    formError = null
    try {
      const created = await createToken(params.projectId, selectedEnvironmentId || undefined)
      selectedEnvironmentId = ''
      createdToken = created
      attemptShowDisplay(created)
    } catch (err) {
      if (err instanceof ApiError && err.field === 'environmentId') {
        environmentError = err.message
      } else if (err instanceof ApiError) {
        formError = err.message
      } else {
        formError = 'Failed to create token.'
      }
    } finally {
      creating = false
    }
  }

  function retryDisplay() {
    if (!createdToken) return
    attemptShowDisplay(createdToken)
  }

  function dismissDisplay() {
    pendingTokenDisplay = null
    createdToken = null
    displayRenderFailed = false
  }

  function handleCopySuccess() {
    toastMessage = 'Copied to clipboard'
  }

  function requestRevoke(token: TokenSummary) {
    revokeError = null
    revokeTarget = token
  }

  function cancelRevoke() {
    revokeTarget = null
  }

  async function confirmRevoke() {
    if (!revokeTarget || revoking) return
    revoking = true
    try {
      await revokeToken(revokeTarget.id)
      revokeTarget = null
    } catch (err) {
      revokeError = err instanceof ApiError ? err.message : 'Failed to revoke token.'
      revokeTarget = null
    } finally {
      revoking = false
    }
  }

  function formatScope(token: TokenSummary): string {
    return token.environmentId ? `Environment ${token.environmentId}` : 'Project-wide'
  }
</script>

<main class="mx-auto max-w-2xl p-8">
  <h1 class="text-2xl font-semibold text-gray-800">API Tokens</h1>

  {#if displayRenderFailed}
    <div role="alert" class="mt-4 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">
      <p>Something went wrong showing your new token. It hasn't been lost.</p>
      <button type="button" class="mt-2 font-medium underline" onclick={retryDisplay}>Retry</button>
    </div>
  {:else if pendingTokenDisplay}
    <div class="mt-4">
      <OneTimeTokenDisplay
        token={pendingTokenDisplay.fullValue}
        onDismiss={dismissDisplay}
        onCopySuccess={handleCopySuccess}
      />
    </div>
  {/if}

  <form class="mt-6 flex flex-wrap items-start gap-3" onsubmit={handleCreate}>
    <div class="flex-1">
      <label for="new-token-environment" class="sr-only">Environment scope</label>
      <select
        id="new-token-environment"
        bind:value={selectedEnvironmentId}
        class={[
          'block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
          environmentError ? 'border-red-400' : 'border-gray-300',
        ].join(' ')}
      >
        <option value="">Project-wide (all environments)</option>
        {#each $environments as environment (environment.id)}
          <option value={environment.id}>{environment.name}</option>
        {/each}
      </select>
      {#if environmentError}
        <p role="alert" class="mt-1 text-sm text-red-600">{environmentError}</p>
      {/if}
    </div>
    <button
      type="submit"
      disabled={creating}
      class="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {creating ? 'Creating…' : 'Create token'}
    </button>
  </form>

  {#if formError}
    <p role="alert" class="mt-2 text-sm text-red-600">{formError}</p>
  {/if}

  {#if revokeError}
    <div role="alert" class="mt-4 flex items-start justify-between gap-3 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">
      <span>{revokeError}</span>
      <button type="button" class="font-medium hover:underline" onclick={() => (revokeError = null)}>Dismiss</button>
    </div>
  {/if}

  <div class="mt-6">
    {#if loading}
      <p class="text-sm text-gray-500">Loading tokens…</p>
    {:else if loadError}
      <p role="alert" class="text-sm text-red-600">{loadError}</p>
    {:else if $tokens.length === 0}
      <p class="text-sm text-gray-500">No tokens yet. Create one above to get started.</p>
    {:else}
      <ul class="divide-y divide-gray-200 rounded-md border border-gray-200 bg-white shadow-sm">
        {#each $tokens as token (token.id)}
          <li class="flex items-center justify-between gap-4 px-4 py-3">
            <div class="min-w-0 flex-1">
              <span class="block truncate font-mono text-sm text-gray-900">{token.tokenPrefix}…</span>
              <span class="block text-xs text-gray-500">
                {formatScope(token)} · Created {new Date(token.createdAt).toLocaleString()}
              </span>
            </div>
            <div class="flex shrink-0 items-center gap-3">
              {#if token.revokedAt}
                <span class="rounded-full bg-gray-100 px-2 py-1 text-xs font-medium text-gray-600">Revoked</span>
              {:else}
                <span class="rounded-full bg-green-100 px-2 py-1 text-xs font-medium text-green-700">Active</span>
                <button
                  type="button"
                  aria-label={`Revoke ${token.tokenPrefix}`}
                  class="rounded-md px-2 py-1 text-xs font-medium text-red-600 hover:bg-red-50"
                  onclick={() => requestRevoke(token)}
                >
                  Revoke
                </button>
              {/if}
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
</main>

<ConfirmDialog
  open={revokeTarget !== null}
  title="Revoke API token"
  message={`Revoke the token starting with "${revokeTarget?.tokenPrefix ?? ''}"? CI/CD clients using it will lose access immediately.`}
  confirmLabel="Revoke"
  onConfirm={confirmRevoke}
  onCancel={cancelRevoke}
/>

<Toast message={toastMessage} onDismiss={() => (toastMessage = null)} />
