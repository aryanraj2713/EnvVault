<script lang="ts">
  // Environment detail route: Variable list with secret reveal, add/edit
  // forms, and delete (task 21.5, Req 9.1-9.10).
  //
  // - Loads Variables for `params.environmentId` on mount, showing a
  //   loading/error state around that fetch (same defensive pattern as
  //   ProjectList/ProjectDetail, even though Req 9 doesn't itemize a
  //   load-failure case the way Req 8.9 does for Environments).
  // - `{#key $route}` in App.svelte remounts this component fresh on every
  //   route change (verified in App.svelte), so a plain mount-time
  //   `$effect` calling `loadVariables` is sufficient for Req 9.4's
  //   "switching Environment or Project re-masks" — `loadVariables` itself
  //   always resets `revealedValues` to a fresh Map, and a fresh mount
  //   naturally starts with no other stale reveal state of its own.
  // - Reveal/edit/delete are all thin wrappers around the store's
  //   `revealVariable`/`updateVariable`/`deleteVariable`: this component
  //   only owns the per-row reveal-error map and the single shared
  //   `ConfirmDialog` for delete (Req 9.8), letting the store's
  //   non-mutation-on-failure behavior do the rest (Req 9.3, 9.6, 9.7,
  //   9.9, 9.10).
  import {
    variables,
    revealedValues,
    loadVariables,
    revealVariable,
    createVariable,
    updateVariable,
    deleteVariable,
    type Variable,
  } from '../stores/variables'
  import { ApiError } from '../lib/apiClient'
  import { buildDotenvExport } from '../lib/dotenvExport'
  import ConfirmDialog from '../components/ConfirmDialog.svelte'
  import Toast from '../components/Toast.svelte'
  import VariableRow from '../components/VariableRow.svelte'

  let { params }: { params: { projectId: string; environmentId: string } } = $props()

  let loading = $state(true)
  let loadError = $state<string | null>(null)

  let newKey = $state('')
  let newValue = $state('')
  let newSecretFlag = $state(false)
  let creating = $state(false)
  let keyError = $state<string | null>(null)
  let valueError = $state<string | null>(null)
  let formError = $state<string | null>(null)

  let revealErrors = $state<Record<string, string>>({})

  let deleteTarget = $state<Variable | null>(null)
  let deleting = $state(false)
  let deleteError = $state<string | null>(null)

  // Single shared Toast for both single-value and copy-as-.env success
  // confirmations (task 21.6, Req 10.3). `VariableRow` signals success via
  // its `onCopySuccess` callback rather than owning a Toast itself.
  let toastMessage = $state<string | null>(null)
  let exportError = $state<string | null>(null)
  let exporting = $state(false)

  $effect(() => {
    ;(async () => {
      loading = true
      loadError = null
      try {
        await loadVariables(params.projectId, params.environmentId)
      } catch (err) {
        loadError = err instanceof ApiError ? err.message : 'Failed to load variables.'
      } finally {
        loading = false
      }
    })()
  })

  async function handleCreate(event: SubmitEvent) {
    event.preventDefault()
    if (creating) return

    creating = true
    keyError = null
    valueError = null
    formError = null
    try {
      await createVariable(params.environmentId, newKey, newValue, newSecretFlag)
      newKey = ''
      newValue = ''
      newSecretFlag = false
    } catch (err) {
      if (err instanceof ApiError && err.field === 'key') {
        keyError = err.message
      } else if (err instanceof ApiError && err.field === 'value') {
        valueError = err.message
      } else if (err instanceof ApiError) {
        formError = err.message
      } else {
        formError = 'Failed to create variable.'
      }
    } finally {
      creating = false
    }
  }

  async function handleReveal(variableId: string) {
    revealErrors = { ...revealErrors, [variableId]: '' }
    delete revealErrors[variableId]
    try {
      await revealVariable(variableId)
    } catch (err) {
      revealErrors = {
        ...revealErrors,
        [variableId]: err instanceof ApiError ? err.message : 'Failed to reveal variable.',
      }
    }
  }

  async function handleEdit(variableId: string, value: string, secretFlag: boolean) {
    await updateVariable(variableId, value, secretFlag)
  }

  function requestDelete(variable: Variable) {
    deleteError = null
    deleteTarget = variable
  }

  function cancelDelete() {
    deleteTarget = null
  }

  async function confirmDelete() {
    if (!deleteTarget || deleting) return
    deleting = true
    try {
      await deleteVariable(deleteTarget.id)
      deleteTarget = null
    } catch (err) {
      deleteError = err instanceof ApiError ? err.message : 'Failed to delete variable.'
      deleteTarget = null
    } finally {
      deleting = false
    }
  }

  function handleCopySuccess() {
    toastMessage = 'Copied to clipboard'
  }

  async function handleCopyAsDotenv() {
    if (exporting) return
    exporting = true
    exportError = null

    let exportText: string
    try {
      exportText = await buildDotenvExport(params.projectId, params.environmentId)
    } catch (err) {
      exportError = err instanceof ApiError ? err.message : 'Failed to retrieve variables for export.'
      exporting = false
      return
    }

    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error('Clipboard access is unavailable')
      }
      await navigator.clipboard.writeText(exportText)
    } catch {
      exportError = 'Failed to copy .env content to clipboard.'
      exporting = false
      return
    }

    exporting = false
    toastMessage = 'Copied .env to clipboard'
  }
</script>

<main class="mx-auto max-w-2xl p-8">
  <div class="flex items-center justify-between gap-4">
    <h1 class="text-2xl font-semibold text-gray-800">Variables</h1>
    <button
      type="button"
      disabled={exporting}
      class="rounded-md border border-gray-300 px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-60"
      onclick={handleCopyAsDotenv}
    >
      {exporting ? 'Copying…' : 'Copy as .env'}
    </button>
  </div>

  {#if exportError}
    <p role="alert" class="mt-2 text-sm text-red-600">{exportError}</p>
  {/if}

  <form class="mt-6 flex flex-wrap items-start gap-3" onsubmit={handleCreate}>
    <div class="flex-1">
      <label for="new-variable-key" class="sr-only">Key</label>
      <input
        id="new-variable-key"
        name="key"
        type="text"
        placeholder="Key"
        required
        bind:value={newKey}
        class={[
          'block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
          keyError ? 'border-red-400' : 'border-gray-300',
        ].join(' ')}
      />
      {#if keyError}
        <p role="alert" class="mt-1 text-sm text-red-600">{keyError}</p>
      {/if}
    </div>
    <div class="flex-1">
      <label for="new-variable-value" class="sr-only">Value</label>
      <input
        id="new-variable-value"
        name="value"
        type="text"
        placeholder="Value"
        required
        bind:value={newValue}
        class={[
          'block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
          valueError ? 'border-red-400' : 'border-gray-300',
        ].join(' ')}
      />
      {#if valueError}
        <p role="alert" class="mt-1 text-sm text-red-600">{valueError}</p>
      {/if}
    </div>
    <label class="flex items-center gap-2 pt-2 text-sm text-gray-700">
      <input type="checkbox" bind:checked={newSecretFlag} />
      Secret
    </label>
    <button
      type="submit"
      disabled={creating}
      class="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {creating ? 'Adding…' : 'Add variable'}
    </button>
  </form>

  {#if formError}
    <p role="alert" class="mt-2 text-sm text-red-600">{formError}</p>
  {/if}

  {#if deleteError}
    <div role="alert" class="mt-4 flex items-start justify-between gap-3 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-700">
      <span>{deleteError}</span>
      <button type="button" class="font-medium hover:underline" onclick={() => (deleteError = null)}>Dismiss</button>
    </div>
  {/if}

  <div class="mt-6">
    {#if loading}
      <p class="text-sm text-gray-500">Loading variables…</p>
    {:else if loadError}
      <p role="alert" class="text-sm text-red-600">{loadError}</p>
    {:else if $variables.length === 0}
      <p class="text-sm text-gray-500">No variables yet. Add one above to get started.</p>
    {:else}
      <ul class="divide-y divide-gray-200 rounded-md border border-gray-200 bg-white shadow-sm">
        {#each $variables as variable (variable.id)}
          <VariableRow
            {variable}
            revealedValue={$revealedValues.get(variable.id)}
            revealError={revealErrors[variable.id] ?? null}
            onReveal={() => handleReveal(variable.id)}
            onEdit={(value, secretFlag) => handleEdit(variable.id, value, secretFlag)}
            onDelete={() => requestDelete(variable)}
            onCopySuccess={handleCopySuccess}
          />
        {/each}
      </ul>
    {/if}
  </div>
</main>

<ConfirmDialog
  open={deleteTarget !== null}
  title="Delete variable"
  message={`Delete "${deleteTarget?.key ?? ''}"? This cannot be undone.`}
  onConfirm={confirmDelete}
  onCancel={cancelDelete}
/>

<Toast message={toastMessage} onDismiss={() => (toastMessage = null)} />
