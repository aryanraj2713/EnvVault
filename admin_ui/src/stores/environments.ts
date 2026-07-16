// Environments store: load/create/delete Environment actions scoped to the
// selected Project (design.md Admin_API endpoint table; Req 8.6, 8.8, 8.9).
//
// - `loadEnvironments` GETs the Environment list for a given Project id. On
//   success it replaces `environments` and clears `environmentsLoadError`
//   (Req 8.6: the UI reads `environments` to render the list, or its own
//   empty-state message when the array is empty). On failure it sets
//   `environmentsLoadError` to the ApiError's message and resets
//   `environments` to an empty array — a failed load should not leave a
//   stale, possibly-wrong-Project list on screen (Req 8.9).
// - `createEnvironment` POSTs `{name}`; on success it appends the returned
//   Environment to the store without requiring a reload (Req 8.8) and
//   returns it so a form component can react (e.g. reset itself). On
//   failure it does not touch the store and rethrows the `ApiError` so the
//   form can display the field-level error (Req 8.2, handled by a future
//   component).
// - `deleteEnvironment` DELETEs with the required `{confirm: true}` body
//   (design.md: `DELETE /admin/api/environments/{id}` requires `confirm`).
//   On success it removes the Environment from the store; on failure it
//   leaves the store untouched and rethrows so the UI can keep the item
//   displayed alongside an error (Req 8.7).
import { writable, type Writable } from 'svelte/store'
import { apiClient } from '../lib/apiClient'

export interface Environment {
  id: string
  name: string
  projectId: string
  createdAt: string
}

/** Environments belonging to the currently selected Project. */
export const environments: Writable<Environment[]> = writable([])

/**
 * Error message from the most recent `loadEnvironments` failure, or `null`
 * if the last load succeeded (or none has been attempted yet). A future
 * `ProjectDetail` component reads this to render the load-failure message
 * required by Req 8.9.
 */
export const environmentsLoadError: Writable<string | null> = writable(null)

/**
 * Loads the Environment list for `projectId` via
 * `GET /admin/api/projects/{id}/environments`.
 *
 * On success, replaces `environments` and clears `environmentsLoadError`.
 * On failure, sets `environmentsLoadError` to the error message and resets
 * `environments` to `[]` (a failed load must not display a stale list that
 * may belong to a previously selected Project).
 */
export async function loadEnvironments(projectId: string): Promise<void> {
  try {
    const result = await apiClient.get<Environment[]>(`/admin/api/projects/${projectId}/environments`)
    environments.set(result)
    environmentsLoadError.set(null)
  } catch (err) {
    environments.set([])
    environmentsLoadError.set(err instanceof Error ? err.message : 'Failed to load environments')
  }
}

/**
 * Creates an Environment scoped to `projectId` via
 * `POST /admin/api/projects/{id}/environments`.
 *
 * On success, appends the created Environment to `environments` (Req 8.8)
 * and returns it. On failure, leaves the store untouched and rethrows the
 * `ApiError` so a create-Environment form can show the field-level error.
 */
export async function createEnvironment(projectId: string, name: string): Promise<Environment> {
  const created = await apiClient.post<Environment>(`/admin/api/projects/${projectId}/environments`, { name })
  environments.update((current) => [...current, created])
  return created
}

/**
 * Deletes an Environment via `DELETE /admin/api/environments/{id}`,
 * confirming as required by the Admin_API.
 *
 * On success, removes the Environment from `environments`. On failure,
 * leaves the store untouched and rethrows the `ApiError` so the UI can
 * display the error while retaining the item in the displayed list
 * (Req 8.7).
 */
export async function deleteEnvironment(id: string): Promise<void> {
  await apiClient.delete(`/admin/api/environments/${id}`, { confirm: true })
  environments.update((current) => current.filter((env) => env.id !== id))
}
