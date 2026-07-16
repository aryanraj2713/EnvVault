<script lang="ts">
  // Project list route (task 21.3, Req 8.1, 8.2, 8.3, 8.4, 8.7).
  //
  // - Loads Projects on mount via the store's `loadProjects` and shows a
  //   loading/error state around that fetch (defensive, same pattern used
  //   for Environment loading elsewhere even though 8.9 is scoped to
  //   Environments).
  // - The create-Project form calls the store's `createProject`, which
  //   already appends to the store on success (Req 8.1) — this component
  //   only clears the input and, on a field-level validation error (Req
  //   8.2), shows `err.message` next to the name field.
  // - Delete is guarded by `ConfirmDialog` (Req 8.3). The store's
  //   `deleteProject` only removes the item on success (Req 8.4); on
  //   rejection it leaves the store untouched, so this component just
  //   needs to surface `err.message` while the Project stays visible (Req
  //   8.7).
  import { projects, loadProjects, createProject, deleteProject, type Project } from '../stores/projects'
  import { ApiError } from '../lib/apiClient'
  import { navigate } from '../lib/router'
  import ConfirmDialog from '../components/ConfirmDialog.svelte'

  let loading = $state(true)
  let loadError = $state<string | null>(null)

  let newProjectName = $state('')
  let creating = $state(false)
  let nameError = $state<string | null>(null)
  let formError = $state<string | null>(null)

  let deleteTarget = $state<Project | null>(null)
  let deleting = $state(false)
  let deleteError = $state<string | null>(null)

  $effect(() => {
    ;(async () => {
      loading = true
      loadError = null
      try {
        await loadProjects()
      } catch (err) {
        loadError = err instanceof ApiError ? err.message : 'Failed to load projects.'
      } finally {
        loading = false
      }
    })()
  })

  async function handleCreate(event: SubmitEvent) {
    event.preventDefault()
    if (creating) return

    creating = true
    nameError = null
    formError = null
    try {
      await createProject(newProjectName)
      newProjectName = ''
    } catch (err) {
      if (err instanceof ApiError && err.field === 'name') {
        nameError = err.message
      } else if (err instanceof ApiError) {
        formError = err.message
      } else {
        formError = 'Failed to create project.'
      }
    } finally {
      creating = false
    }
  }

  function handleRowClick(project: Project) {
    navigate(`/projects/${project.id}`)
  }

  function requestDelete(project: Project, event: MouseEvent) {
    event.stopPropagation()
    deleteError = null
    deleteTarget = project
  }

  function cancelDelete() {
    deleteTarget = null
  }

  async function confirmDelete() {
    if (!deleteTarget || deleting) return
    deleting = true
    try {
      await deleteProject(deleteTarget.id)
      deleteTarget = null
    } catch (err) {
      deleteError = err instanceof ApiError ? err.message : 'Failed to delete project.'
      deleteTarget = null
    } finally {
      deleting = false
    }
  }
</script>

<main class="mx-auto max-w-2xl p-8">
  <h1 class="text-2xl font-semibold text-gray-800">Projects</h1>

  <form class="mt-6 flex items-start gap-3" onsubmit={handleCreate}>
    <div class="flex-1">
      <label for="new-project-name" class="sr-only">Project name</label>
      <input
        id="new-project-name"
        name="name"
        type="text"
        placeholder="New project name"
        required
        bind:value={newProjectName}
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
      {creating ? 'Creating…' : 'Create project'}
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
      <p class="text-sm text-gray-500">Loading projects…</p>
    {:else if loadError}
      <p role="alert" class="text-sm text-red-600">{loadError}</p>
    {:else if $projects.length === 0}
      <p class="text-sm text-gray-500">No projects yet. Create one above to get started.</p>
    {:else}
      <ul class="divide-y divide-gray-200 rounded-md border border-gray-200 bg-white shadow-sm">
        {#each $projects as project (project.id)}
          <li class="flex items-center justify-between gap-4 px-4 py-3 hover:bg-gray-50">
            <button
              type="button"
              class="min-w-0 flex-1 text-left"
              onclick={() => handleRowClick(project)}
            >
              <span class="block truncate font-medium text-gray-900">{project.name}</span>
              <span class="block text-xs text-gray-500">
                {project.environmentCount} {project.environmentCount === 1 ? 'environment' : 'environments'}
              </span>
            </button>
            <button
              type="button"
              aria-label={`Delete ${project.name}`}
              class="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-red-600 hover:bg-red-50"
              onclick={(event) => requestDelete(project, event)}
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
  title="Delete project"
  message={`Delete "${deleteTarget?.name ?? ''}"? This cannot be undone.`}
  onConfirm={confirmDelete}
  onCancel={cancelDelete}
/>
