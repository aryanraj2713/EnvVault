import { defineConfig } from 'vitest/config'
import { svelte } from '@sveltejs/vite-plugin-svelte'

// Separate from `vite.config.ts` so the app build config stays untouched by
// test-only concerns (jsdom environment, globals). Used by `vitest` (task
// 20.1 onward) to unit-test stores/components without a browser.
export default defineConfig({
  plugins: [svelte()],
  resolve: {
    // Without this, Vite resolves Svelte's server-side (SSR) build under
    // Vitest instead of the client build, which breaks
    // @testing-library/svelte's `mount`-based rendering (task 21.1+).
    conditions: ['browser'],
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts'],
  },
})
