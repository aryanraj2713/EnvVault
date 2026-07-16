// Minimal hand-rolled hash router.
//
// Kept intentionally small (no `svelte-spa-router` dependency) per Req 16.3
// (bundle-size footprint goal) — the Admin_UI only ever needs five routes
// and one auth guard, which a ~60-line module can express directly.
//
// Hash-based (`#/projects/123`) rather than path-based routing is used so
// that deep links keep working when the Backend_API serves the built UI as
// static files (design.md: `StaticFiles` mount at `/`) without requiring a
// server-side SPA fallback route for every client path.
import { derived, writable, type Readable } from 'svelte/store'
import type { Component } from 'svelte'
import { isAuthenticated } from '../stores/session'

export interface RouteMatch {
  component: Component<{ params: Record<string, string> }>
  params: Record<string, string>
  requiresAuth: boolean
}

interface RouteDefinition {
  /** e.g. `/projects/:projectId/environments/:environmentId` */
  pattern: string
  component: Component<any>
  requiresAuth: boolean
}

const paramName = (segment: string) => segment.slice(1)

function matchPattern(pattern: string, path: string): Record<string, string> | null {
  const patternParts = pattern.split('/').filter(Boolean)
  const pathParts = path.split('/').filter(Boolean)
  if (patternParts.length !== pathParts.length) return null

  const params: Record<string, string> = {}
  for (let i = 0; i < patternParts.length; i++) {
    const part = patternParts[i]
    if (part.startsWith(':')) {
      params[paramName(part)] = decodeURIComponent(pathParts[i])
    } else if (part !== pathParts[i]) {
      return null
    }
  }
  return params
}

/** Reads the current path out of `location.hash` (`#/foo` -> `/foo`). */
function currentHashPath(): string {
  const hash = window.location.hash
  if (!hash || hash === '#') return '/'
  return hash.slice(1) || '/'
}

/** Reactive current path, updated on every `hashchange`. */
export const currentPath = writable(currentHashPath())

if (typeof window !== 'undefined') {
  window.addEventListener('hashchange', () => {
    currentPath.set(currentHashPath())
  })
}

/** Navigates to `path` (e.g. `navigate('/projects/123')`). */
export function navigate(path: string): void {
  window.location.hash = `#${path}`
}

/**
 * Builds a reactive `RouteMatch` store from a route table. Falls back to
 * `notFound` when no pattern matches, and to `login` whenever a matched
 * route `requiresAuth` and the session store reports the Admin_User is not
 * authenticated (the authenticated-route guard).
 */
export function createRouter(
  routes: RouteDefinition[],
  login: Component<any>,
  notFound: Component<any>,
): Readable<RouteMatch> {
  return derived([currentPath, isAuthenticated], ([path, authed]) => {
    for (const route of routes) {
      const params = matchPattern(route.pattern, path)
      if (params === null) continue

      if (route.requiresAuth && !authed) {
        return { component: login, params: {}, requiresAuth: false }
      }
      return { component: route.component, params, requiresAuth: route.requiresAuth }
    }

    return { component: notFound, params: {}, requiresAuth: false }
  })
}

export type { RouteDefinition }
