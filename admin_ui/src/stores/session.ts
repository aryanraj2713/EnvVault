// Session store: login/logout actions, the current Admin_User's
// authentication state, and redirect-to-login on session expiry.
//
// - `login`/`logout` call the Admin_API's session endpoints (design.md
//   "Admin_API auth"); the `envvault_session` cookie itself is set/cleared
//   by the browser via `apiClient`'s `credentials: 'include'` — this store
//   only tracks whether the Admin_UI believes it's authenticated.
// - Login failures (Req 6.2) surface the Admin_API's single fixed error
//   message; the store never inspects it for field-specific detail since
//   the API intentionally doesn't provide any.
// - Any 401 from any Admin_API call (Req 6.5, expired/invalid session)
//   flips `isAuthenticated` back to false and redirects to `/login` via the
//   `onUnauthorized` hook registered on the shared `apiClient`.
import { writable } from 'svelte/store'
import { apiClient } from '../lib/apiClient'
import { navigate } from '../lib/router'

/** Whether the Admin_UI currently believes the Admin_User is authenticated. */
export const isAuthenticated = writable(false)

apiClient.onUnauthorized = () => {
  isAuthenticated.set(false)
  navigate('/login')
}

/**
 * Logs in via `POST /admin/api/auth/login`. On success, marks the session
 * authenticated and navigates home. On failure, marks the session
 * unauthenticated and rethrows the `ApiError` so the Login form can display
 * its message (Req 6.2's single fixed message).
 */
export async function login(username: string, password: string): Promise<void> {
  try {
    await apiClient.post('/admin/api/auth/login', { username, password })
    isAuthenticated.set(true)
    navigate('/')
  } catch (err) {
    isAuthenticated.set(false)
    throw err
  }
}

/**
 * Logs out via `POST /admin/api/auth/logout` (Req 6.5), then marks the
 * session unauthenticated and navigates to the login screen regardless of
 * whether the request succeeds (an already-expired session still means the
 * Admin_UI should end up logged out locally).
 */
export async function logout(): Promise<void> {
  try {
    await apiClient.post('/admin/api/auth/logout')
  } finally {
    isAuthenticated.set(false)
    navigate('/login')
  }
}
