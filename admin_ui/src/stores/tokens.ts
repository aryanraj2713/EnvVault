// Tokens store: load/create/revoke API_Token actions for the selected
// Project (Req 11.5, 11.7).
//
// - The full token value is only ever returned once, as the response of a
//   successful create call (design.md "One-Time API_Token Display"). This
//   store's writable `tokens` list NEVER holds that value — only the
//   prefix + metadata the Admin_API returns for list/detail calls (Req
//   11.5). `createToken` hands the full value back to its caller so a
//   transient component (`OneTimeTokenDisplay`, task 21.7) can display it
//   without it ever touching persisted state.
// - `revokeToken` only flips a token's displayed status to revoked once
//   the Admin_API has confirmed the revocation (Req 11.7); on rejection it
//   propagates the `ApiError` and leaves the token's entry untouched so the
//   prior displayed status is preserved (Req 11.9).
import { writable, type Writable } from 'svelte/store'
import { apiClient } from '../lib/apiClient'

/**
 * An API_Token as returned by list/detail Admin_API calls: prefix +
 * metadata only. Never carries the full token value.
 */
export interface TokenSummary {
  id: string
  projectId: string
  environmentId: string | null
  tokenPrefix: string
  createdAt: string
  revokedAt: string | null
}

/**
 * The one-time response shape from `POST /admin/api/projects/{id}/tokens`.
 * `fullValue` is only ever the return value of `createToken` — it is never
 * written into the `tokens` store.
 */
export interface CreatedToken {
  summary: TokenSummary
  fullValue: string
}

/** API_Tokens for the currently selected Project (prefix + metadata only). */
export const tokens: Writable<TokenSummary[]> = writable([])

/**
 * Loads the API_Token list for a Project via
 * `GET /admin/api/projects/{id}/tokens` (Req 11.5) and replaces `tokens`.
 */
export async function loadTokens(projectId: string): Promise<void> {
  const list = await apiClient.get<TokenSummary[]>(`/admin/api/projects/${projectId}/tokens`)
  tokens.set(list)
}

/**
 * Creates an API_Token via `POST /admin/api/projects/{id}/tokens`. On
 * success, appends the returned summary (without the full value) to
 * `tokens` and returns the full `CreatedToken` (summary + fullValue) so a
 * transient one-time display can show it exactly once (Req 11.1-11.4). On
 * failure, propagates the `ApiError` without mutating `tokens`.
 */
export async function createToken(projectId: string, environmentId?: string): Promise<CreatedToken> {
  const created = await apiClient.post<CreatedToken>(`/admin/api/projects/${projectId}/tokens`, {
    environmentId,
  })

  tokens.update((current) => [...current, created.summary])

  return created
}

/**
 * Revokes an API_Token via `POST /admin/api/tokens/{id}/revoke`. On
 * success, updates that token's entry in `tokens` to reflect the
 * confirmed `revokedAt` from the Admin_API's response (Req 11.7). On
 * failure, propagates the `ApiError` and leaves the token's entry
 * unchanged so its prior displayed status is preserved (Req 11.9).
 */
export async function revokeToken(id: string): Promise<void> {
  const revoked = await apiClient.post<TokenSummary>(`/admin/api/tokens/${id}/revoke`)
  tokens.update((current) => current.map((token) => (token.id === id ? revoked : token)))
}
