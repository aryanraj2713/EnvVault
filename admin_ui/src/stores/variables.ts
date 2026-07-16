// Variables store: load/create/update/delete/reveal Variable actions for the
// selected Environment, plus the reveal-state lifecycle (design.md "Secret
// Reveal/Mask State Machine"; Req 9.1, 9.2, 9.4, 9.5, 9.7).
//
// - Default state is masked (Req 9.1): a Variable's decrypted value is only
//   ever known to the Admin_UI if its id is present in `revealedValues`, a
//   plain in-memory `Map<variableId, plaintext>` that is never persisted.
// - `loadVariables` GETs the list for `(projectId, environmentId)` and
//   *always* resets `revealedValues` to a fresh empty Map, whether the pair
//   changed or a caller simply reloaded the same Environment/Project (Req
//   9.4: reload, or switching Environment/Project, both re-mask).
// - `revealVariable` POSTs to the reveal endpoint; on success it adds the
//   decrypted value to `revealedValues` for that id only; on failure it
//   leaves `revealedValues` untouched and rethrows the `ApiError` so the
//   caller can display it while keeping the row masked (Req 9.2, 9.3).
// - `createVariable`/`updateVariable`/`deleteVariable` mutate `variables`
//   only from the Admin_API's confirmed response (never an optimistic
//   guess), per Req 9.5/9.7. `updateVariable` additionally clears any
//   stale revealed plaintext for that id, since a just-changed Value could
//   otherwise be displayed unmasked with an outdated plaintext.
import { writable, type Writable } from 'svelte/store'
import { apiClient } from '../lib/apiClient'

/** A Variable as surfaced to the Admin_UI (camelCase, decoded from the Admin_API's JSON). */
export interface Variable {
  id: string
  key: string
  /** Non-secret Value, or `null`/absent for a Secret_Variable until revealed. */
  value: string | null
  secretFlag: boolean
}

/** Wire shape returned by the Admin_API for a single Variable. */
interface VariableResponse {
  id: string
  key: string
  value: string | null
  secret_flag: boolean
}

/** Wire shape returned by `POST /admin/api/variables/{id}/reveal`. */
interface RevealResponse {
  value: string
}

function fromResponse(data: VariableResponse): Variable {
  return {
    id: data.id,
    key: data.key,
    value: data.value ?? null,
    secretFlag: data.secret_flag,
  }
}

/** Variables belonging to the currently loaded (Project, Environment) pair. */
export const variables: Writable<Variable[]> = writable([])

/**
 * Decrypted Plaintext_Values revealed via `revealVariable`, keyed by
 * Variable id. A Variable's Value is masked unless its id is present here.
 * Reset to an empty Map on every `loadVariables` call (Req 9.1, 9.4), and
 * on any successful `updateVariable`/`deleteVariable` for that id.
 */
export const revealedValues: Writable<Map<string, string>> = writable(new Map())

/**
 * Loads the Variable list for the given Environment via
 * `GET /admin/api/environments/{id}/variables` and replaces `variables`.
 *
 * Unconditionally clears `revealedValues` to a fresh empty Map — both when
 * `environmentId`/`projectId` differ from whatever was previously loaded
 * (switching Environment or Project) and when they're the same (a plain
 * reload), matching Req 9.4's "reloading the Variable list ... re-masks by
 * default" and design.md's re-initialization rule.
 *
 * `projectId` is accepted to match the store's documented lifecycle key
 * `(projectId, environmentId)`; the list itself is fetched by
 * `environmentId` since Variables are scoped to an Environment.
 */
export async function loadVariables(projectId: string, environmentId: string): Promise<void> {
  void projectId
  const data = await apiClient.get<VariableResponse[]>(`/admin/api/environments/${environmentId}/variables`)
  variables.set(data.map(fromResponse))
  revealedValues.set(new Map())
}

/**
 * Reveals a Secret_Variable's Plaintext_Value via
 * `POST /admin/api/variables/{id}/reveal` (Req 9.2).
 *
 * On success, adds the decrypted value to `revealedValues` for `variableId`
 * only. On failure, leaves `revealedValues` untouched and rethrows the
 * `ApiError` so the caller can show an error while keeping the row masked
 * (Req 9.3).
 */
export async function revealVariable(variableId: string): Promise<void> {
  const data = await apiClient.post<RevealResponse>(`/admin/api/variables/${variableId}/reveal`)
  revealedValues.update((current) => {
    const next = new Map(current)
    next.set(variableId, data.value)
    return next
  })
}

/**
 * Creates a Variable via `POST /admin/api/environments/{id}/variables`.
 *
 * On success, appends the confirmed Variable to `variables`, masked or
 * unmasked strictly per its confirmed `secretFlag` (Req 9.5). On failure,
 * leaves the store untouched and rethrows the `ApiError`.
 */
export async function createVariable(
  environmentId: string,
  key: string,
  value: string,
  secretFlag: boolean,
): Promise<Variable> {
  const data = await apiClient.post<VariableResponse>(`/admin/api/environments/${environmentId}/variables`, {
    key,
    value,
    secret_flag: secretFlag,
  })
  const created = fromResponse(data)
  variables.update((current) => [...current, created])
  return created
}

/**
 * Updates a Variable's Value/Secret_Flag via `PUT /admin/api/variables/{id}`
 * (Key is immutable and not sent).
 *
 * On success, replaces the entry in `variables` with the confirmed
 * response, masked/unmasked strictly per the confirmed `secretFlag` (Req
 * 9.7), and removes any stale revealed plaintext for this id from
 * `revealedValues` (a previously revealed value could otherwise linger
 * after the underlying Value changed). On failure, leaves both stores
 * untouched and rethrows the `ApiError`.
 */
export async function updateVariable(variableId: string, value: string, secretFlag: boolean): Promise<Variable> {
  const data = await apiClient.put<VariableResponse>(`/admin/api/variables/${variableId}`, {
    value,
    secret_flag: secretFlag,
  })
  const updated = fromResponse(data)
  variables.update((current) => current.map((v) => (v.id === variableId ? updated : v)))
  revealedValues.update((current) => {
    if (!current.has(variableId)) {
      return current
    }
    const next = new Map(current)
    next.delete(variableId)
    return next
  })
  return updated
}

/**
 * Deletes a Variable via `DELETE /admin/api/variables/{id}` (Req 9.9).
 *
 * On success, removes it from `variables` and from `revealedValues`. On
 * failure, leaves both untouched and rethrows the `ApiError` so the item
 * stays in the displayed list (Req 9.10).
 */
export async function deleteVariable(variableId: string): Promise<void> {
  await apiClient.delete(`/admin/api/variables/${variableId}`)
  variables.update((current) => current.filter((v) => v.id !== variableId))
  revealedValues.update((current) => {
    if (!current.has(variableId)) {
      return current
    }
    const next = new Map(current)
    next.delete(variableId)
    return next
  })
}
