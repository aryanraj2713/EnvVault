<script lang="ts">
  // App shell: wires the hand-rolled router (`lib/router.ts`) to the five
  // top-level routes and mounts whichever component currently matches.
  // Real content for each route is filled in by tasks 21.2-21.7; the
  // authenticated-route guard itself (redirecting to Login when
  // `isAuthenticated` is false) lives in `createRouter`.
  import { createRouter, type RouteDefinition } from './lib/router'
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
</script>

{#key $route}
  <CurrentRoute params={$route.params} />
{/key}
