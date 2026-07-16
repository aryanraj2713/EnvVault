<script lang="ts">
  // Project detail route: Environment list + create-Environment form for a
  // selected Project (task 21.4, Req 8.6, 8.8, 8.9).
  //
  // - Loads Environments for `params.projectId` on mount via the store's
  //   `loadEnvironments`, which already sets `environmentsLoadError` on
  //   failure and resets `environments` to `[]` (Req 8.9) rather than
  //   throwing, so this component just reads those two stores directly.
  // - The create-Environment form calls the store's `createEnvironment`,
  //   which appends to the store on success (Req 8.8) — this component
  //   only clears the input and, on a field-level validation error,
  //   displays `err.message` next to the name field (Req 8.2, same
  //   pattern as ProjectList's create-Project form).
  // - Delete is guarded by `ConfirmDialog`, mirroring ProjectList, since
  //   Req 8.3/8.4/8.7's confirm-before-delete / remove-on-success /
  //   retain-on-failure rules apply generically to "Project or
  //   Environment" deletion.
  import { environments, environmentsLoadError, loadEnvironments, createEnvironment, deleteEnvironment, type Environment } from '../stores/environments'
  import { ApiError } from '../lib/apiClient'
  import { navigate } from '../lib/router'
  import ConfirmDialog from '../components/ConfirmDialog.svelte'

  let { params }: { params: { projectId: string } } = $props()

  let newEnvironmentName = $state('')
  let creating = $state(false)
  let nameError = $state<string | null>(null)
  let formError = $state<string | null>(null)

  let deleteTarget = $state<Environment | null>(null)
  let deleting = $state(false)
  let deleteError = $state<string | null>(null)

  $effect(() => {
    loadEnvironments(params.projectId)
  })

  async function handleCreate(event: SubmitEvent) {
    event.preventDefault()
    if (creating) return

    creating = true
    nameError = null
    formError = null
    try {
      await createEnvironment(params.projectId, newEnvironmentName)
      newEnvironmentName = ''
    } catch (err) {
      if (err instanceof ApiError && err.field === 'name') {
        nameError = err.message
      } else if (err instanceof ApiError) {
        formError = err.message
      } else {
        formError = 'Failed to create environment.'
      }
    } finally {
      creating = false
    }
  }

  function handleRowClick(environment: Environment) {
    navigate(`/projects/${params.projectId}/environments/${environment.id}`)
  }

  function requestDelete(environment: Environment, event: MouseEvent) {
    event.stopPropagation()
    deleteError = null
    deleteTarget = environment
  }

  function cancelDelete() {
    deleteTarget = null
  }

  async function confirmDelete() {
    if (!deleteTarget || deleting) return
    deleting = true
    try {
      await deleteEnvironment(deleteTarget.id)
      deleteTarget = null
    } catch (err) {
      deleteError = err instanceof ApiError ? err.message : 'Failed to delete environment.'
      deleteTarget = null
    } finally {
      deleting = false
    }
  }
</script>

<main class="mx-auto max-w-2xl p-8">
  <h1 class="text-2xl font-semibold text-gray-800">Environments</h1>

  <form class="mt-6 flex items-start gap-3" onsubmit={handleCreate}>
    <div class="flex-1">
      <label for="new-environment-name" class="sr-only">Environment name</label>
      <input
        id="new-environment-name"
        name="name"
        type="text"
        placeholder="New environment name"
        required
        bind:value={newEnvironmentName}
        class={[
          'block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
          nameError ? 'border-red-400' : 'border-gray-300',
        ].join(' ')}
      />
      {#if nameError}
        <p role="alert" class="mt-1 text-sm text-red-600">{nameError}</p>
      {/if}
    </div>
    <button
      type="submit"
      disabled={creating}
      class="rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
    >
      {creating ? 'Creating…' : 'Create environment'}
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
    {#if $environmentsLoadError}
      <p role="alert" class="text-sm text-red-600">{$environmentsLoadError}</p>
    {:else if $environments.length === 0}
      <p class="text-sm text-gray-500">No environments yet. Create one below to get started.</p>
    {:else}
      <ul class="divide-y divide-gray-200 rounded-md border border-gray-200 bg-white shadow-sm">
        {#each $environments as environment (environment.id)}
          <li class="flex items-center justify-between gap-4 px-4 py-3 hover:bg-gray-50">
            <button
              type="button"
              class="min-w-0 flex-1 text-left"
              onclick={() => handleRowClick(environment)}
            >
              <span class="block truncate font-medium text-gray-900">{environment.name}</span>
            </button>
            <button
              type="button"
              aria-label={`Delete ${environment.name}`}
              class="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-red-600 hover:bg-red-50"
              onclick={(event) => requestDelete(environment, event)}
            >
              Delete
            </button>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
</main>

<ConfirmDialog
  open={deleteTarget !== null}
  title="Delete environment"
  message={`Delete "${deleteTarget?.name ?? ''}"? This cannot be undone.`}
  onConfirm={confirmDelete}
  onCancel={cancelDelete}
/>
