<script lang="ts">
  // Login route (task 21.2, Req 6.1, 6.2). Wires a simple username/password
  // form to the session store's `login`. On success, `login` itself
  // navigates to `/`, so this component only needs to handle the pending
  // and error states.
  import { login } from '../stores/session'
  import { ApiError } from '../lib/apiClient'

  let username = $state('')
  let password = $state('')
  let submitting = $state(false)
  // Req 6.2: a single fixed error message, shown verbatim with no
  // per-field detail — the Admin_API intentionally doesn't distinguish
  // which of username/password was wrong.
  let errorMessage = $state<string | null>(null)

  async function handleSubmit(event: SubmitEvent) {
    event.preventDefault()
    if (submitting) return

    submitting = true
    errorMessage = null
    try {
      await login(username, password)
    } catch (err) {
      errorMessage = err instanceof ApiError ? err.message : 'Login failed.'
    } finally {
      submitting = false
    }
  }
</script>

<main class="flex min-h-screen items-center justify-center bg-gray-50">
  <div class="w-full max-w-sm rounded-lg bg-white p-8 shadow-md">
    <h1 class="text-2xl font-semibold text-gray-800">EnvVault</h1>
    <p class="mt-1 text-sm text-gray-500">Sign in to manage your Projects.</p>

    <form class="mt-6 space-y-4" onsubmit={handleSubmit}>
      <div>
        <label for="username" class="block text-sm font-medium text-gray-700">Username</label>
        <input
          id="username"
          name="username"
          type="text"
          autocomplete="username"
          required
          bind:value={username}
          class={[
            'mt-1 block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
            errorMessage ? 'border-red-400' : 'border-gray-300',
          ].join(' ')}
        />
      </div>

      <div>
        <label for="password" class="block text-sm font-medium text-gray-700">Password</label>
        <input
          id="password"
          name="password"
          type="password"
          autocomplete="current-password"
          required
          bind:value={password}
          class={[
            'mt-1 block w-full rounded-md border px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500',
            errorMessage ? 'border-red-400' : 'border-gray-300',
          ].join(' ')}
        />
      </div>

      {#if errorMessage}
        <p role="alert" class="text-sm text-red-600">{errorMessage}</p>
      {/if}

      <button
        type="submit"
        disabled={submitting}
        class="w-full rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
      >
        {submitting ? 'Signing in…' : 'Sign in'}
      </button>
    </form>
  </div>
</main>
