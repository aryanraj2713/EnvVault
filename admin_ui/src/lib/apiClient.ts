// Thin wrapper around `fetch` for talking to the Backend_API's Admin_API.
//
// Responsibilities (Req 16.3 / design.md "Error Handling"):
// - Always send credentials so the `envvault_session` cookie is included.
// - Serialize/deserialize JSON request and response bodies.
// - Parse the Admin_API's error response shapes into a single typed
//   `ApiError` the rest of the app can branch on (field-level validation
//   errors vs. generic messages), regardless of which endpoint produced
//   them.

/** HTTP methods used by the Admin_API. */
export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'DELETE'

/**
 * Normalized error shape for any failed Admin_API request.
 *
 * `field` is present for validation errors (HTTP 422, e.g.
 * `{"field": "name", "message": "..."}`) so the UI can attach the message
 * next to the offending form field; it is absent for not-found (404),
 * auth (401), and server-side (500/503) errors, which only carry
 * `{"message": "..."}`.
 */
export class ApiError extends Error {
  readonly status: number
  readonly field?: string

  constructor(status: number, message: string, field?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.field = field
  }
}

export interface ApiClientOptions {
  /** Base URL prepended to every request path. Defaults to same-origin. */
  baseUrl?: string
}

export interface RequestOptions {
  method?: HttpMethod
  /** JSON-serializable request body. Omit for GET/DELETE without a body. */
  body?: unknown
  /** Additional headers to merge in (rarely needed). */
  headers?: Record<string, string>
  signal?: AbortSignal
}

/**
 * Attempts to parse a Admin_API error response body into an `ApiError`.
 * Falls back to a generic message if the body isn't the expected shape
 * (e.g. a non-JSON response from an upstream proxy, or an empty body).
 */
async function parseErrorResponse(response: Response): Promise<ApiError> {
  let field: string | undefined
  let message = `Request failed with status ${response.status}`

  try {
    const data = await response.json()
    if (data && typeof data === 'object') {
      if (typeof (data as { message?: unknown }).message === 'string') {
        message = (data as { message: string }).message
      }
      if (typeof (data as { field?: unknown }).field === 'string') {
        field = (data as { field: string }).field
      }
    }
  } catch {
    // Response body was empty or not JSON; keep the generic message.
  }

  return new ApiError(response.status, message, field)
}

/**
 * Minimal fetch wrapper for the Admin_API: sends cookies, encodes/decodes
 * JSON, and raises a typed `ApiError` on any non-2xx response.
 */
export class ApiClient {
  private readonly baseUrl: string

  /**
   * Optional hook invoked whenever a request fails with a 401 (missing,
   * invalid, or expired Admin_Session/token). The session store (Req 6.5)
   * registers a handler here to flip its authenticated state and redirect
   * to `/login`, so every call site gets that behavior for free without
   * having to check `err.status === 401` itself.
   */
  onUnauthorized?: () => void

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = options.baseUrl ?? ''
  }

  /** Runs `parseErrorResponse` and fires `onUnauthorized` for 401s before throwing. */
  private async toApiError(response: Response): Promise<ApiError> {
    const error = await parseErrorResponse(response)
    if (error.status === 401) {
      this.onUnauthorized?.()
    }
    return error
  }

  async request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    const { method = 'GET', body, headers, signal } = options

    const init: RequestInit = {
      method,
      // Ensures the `envvault_session` cookie is sent/received (design.md
      // Auth Middleware Design: opaque session cookie, HttpOnly, SameSite=Lax).
      credentials: 'include',
      headers: {
        Accept: 'application/json',
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...headers,
      },
      signal,
    }

    if (body !== undefined) {
      init.body = JSON.stringify(body)
    }

    const response = await fetch(`${this.baseUrl}${path}`, init)

    if (!response.ok) {
      throw await this.toApiError(response)
    }

    // Some endpoints (e.g. 204 No Content, or the plain-text Dotenv_Export)
    // have no JSON body; callers that expect that use `requestText` instead.
    if (response.status === 204) {
      return undefined as T
    }

    return (await response.json()) as T
  }

  /** Variant for endpoints that return `text/plain` (e.g. Dotenv_Export). */
  async requestText(path: string, options: RequestOptions = {}): Promise<string> {
    const { method = 'GET', headers, signal } = options

    const response = await fetch(`${this.baseUrl}${path}`, {
      method,
      credentials: 'include',
      headers,
      signal,
    })

    if (!response.ok) {
      throw await this.toApiError(response)
    }

    return response.text()
  }

  get<T>(path: string, options?: Omit<RequestOptions, 'method' | 'body'>): Promise<T> {
    return this.request<T>(path, { ...options, method: 'GET' })
  }

  post<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>): Promise<T> {
    return this.request<T>(path, { ...options, method: 'POST', body })
  }

  put<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>): Promise<T> {
    return this.request<T>(path, { ...options, method: 'PUT', body })
  }

  delete<T>(path: string, body?: unknown, options?: Omit<RequestOptions, 'method' | 'body'>): Promise<T> {
    return this.request<T>(path, { ...options, method: 'DELETE', body })
  }
}

/** Default client instance talking to the same-origin Admin_API. */
export const apiClient = new ApiClient()
