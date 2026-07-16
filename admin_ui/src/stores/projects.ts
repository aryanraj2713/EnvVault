// Projects store: load/create/delete Project actions backed by Admin_API
// calls (design.md Admin_API Endpoints table).
//
// - `loadProjects` (Req 8.6/8.9 support) fetches the list ordered by
//   created_at asc with Environment counts, replacing the store contents.
// - `createProject` (Req 8.1) appends the newly created Project to the
//   store on success so the Admin_UI shows it without a reload; on
//   failure it leaves the store untouched and rethrows the `ApiError` so a
//   future form component can read `err.field` and display the message
//   next to the offending field (Req 8.2).
// - `deleteProject` (Req 8.4) removes the Project from the store only
//   after the Admin_API confirms deletion; on failure it leaves the store
//   untouched and rethrows the `ApiError` so the item stays in the
//   displayed list (Req 8.7).
import { writable, type Writable } from 'svelte/store'
import { apiClient } from '../lib/apiClient'

/** A Project as surfaced to the Admin_UI (camelCase, decoded from the Admin_API's JSON). */
export interface Project {
  id: string
  name: string
  environmentCount: number
  createdAt: string
}

/** Wire shape returned by the Admin_API for a single Project. */
interface ProjectResponse {
  id: string
  name: string
  environment_count: number
  created_at: string
}

function fromResponse(data: ProjectResponse): Project {
  return {
    id: data.id,
    name: data.name,
    environmentCount: data.environment_count,
    createdAt: data.created_at,
  }
}

/** Current list of Projects, ordered by created_at asc. */
export const projects: Writable<Project[]> = writable([])

/**
 * Loads the full Project list from `GET /admin/api/projects` and replaces
 * the store contents.
 */
export async function loadProjects(): Promise<void> {
  const data = await apiClient.get<ProjectResponse[]>('/admin/api/projects')
  projects.set(data.map(fromResponse))
}

/**
 * Creates a Project via `POST /admin/api/projects`. On success, appends
 * the new Project to the store (Req 8.1) and returns it. On failure,
 * leaves the store untouched and rethrows the `ApiError` (Req 8.2) so the
 * caller can display `err.field`/`err.message` next to the form field.
 */
export async function createProject(name: string): Promise<Project> {
  const data = await apiClient.post<ProjectResponse>('/admin/api/projects', { name })
  const project = fromResponse(data)
  projects.update((current) => [...current, project])
  return project
}

/**
 * Deletes a Project via `DELETE /admin/api/projects/{id}` with the
 * required confirmation body. On success, removes it from the store
 * (Req 8.4). On failure, leaves the store untouched and rethrows the
 * `ApiError` so the item is retained in the displayed list (Req 8.7).
 */
export async function deleteProject(id: string): Promise<void> {
  await apiClient.delete(`/admin/api/projects/${id}`, { confirm: true })
  projects.update((current) => current.filter((project) => project.id !== id))
}
