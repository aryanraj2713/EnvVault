<script lang="ts">
  // App shell: wires the hand-rolled router (`lib/router.ts`) to the five
  // top-level routes and mounts whichever component currently matches.
  // Real content for each route is filled in by tasks 21.2-21.7; the
  // authenticated-route guard itself (redirecting to Login when
  // `isAuthenticated` is false) lives in `createRouter`.
  //
  // A thin, persistent top bar wraps every authenticated route so there's
  // always a visible way to reach the auto-generated API docs (FastAPI's
  // `/docs`, served by the Backend_API itself — see main.py) and to log
  // out, without needing a dedicated route for either.
  import { createRouter, type RouteDefinition } from './lib/router'
  import { isAuthenticated, logout } from './stores/session'
  import { navigate } from './lib/router'
  import Login from './routes/Login.svelte'
  import ProjectList from './routes/ProjectList.svelte'
  import ProjectDetail from './routes/ProjectDetail.svelte'
  import EnvironmentDetail from './routes/EnvironmentDetail.svelte'
  import TokenList from './routes/TokenList.svelte'
  import NotFound from './routes/NotFound.svelte'

  const routes: RouteDefinition[] = [
    { pattern: '/login', component: Login, requiresAuth: false },
    { pattern: '/', component: ProjectList, requiresAuth: true },
    { pattern: '/projects/:projectId', component: ProjectDetail, requiresAuth: true },
    {
      pattern: '/projects/:projectId/environments/:environmentId',
      component: EnvironmentDetail,
      requiresAuth: true,
    },
    { pattern: '/projects/:projectId/tokens', component: TokenList, requiresAuth: true },
  ]

  const route = createRouter(routes, Login, NotFound)
  const CurrentRoute = $derived($route.component)

  function handleLogout() {
    void logout()
  }
</script>

{#if $isAuthenticated}
  <header class="flex items-center justify-between border-b border-gray-200 bg-white px-6 py-3">
    <button
      type="button"
      class="text-sm font-semibold text-gray-800 hover:text-gray-900"
      onclick={() => navigate('/')}
    >
      EnvVault
    </button>
    <nav class="flex items-center gap-4 text-sm">
      <a
        href="/docs"
        target="_blank"
        rel="noopener noreferrer"
        class="font-medium text-blue-600 hover:text-blue-700 hover:underline"
      >
        API Docs
      </a>
      <button
        type="button"
        class="font-medium text-gray-600 hover:text-gray-800"
        onclick={handleLogout}
      >
        Log out
      </button>
    </nav>
  </header>
{/if}

{#key $route}
  <CurrentRoute params={$route.params} />
{/key}
