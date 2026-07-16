import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [tailwindcss(), svelte()],
  build: {
    // Fails the build loudly if the initial bundle grows past the Req 16.3 budget (500KB before compression).
    chunkSizeWarningLimit: 500,
  },
})
