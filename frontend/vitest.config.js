import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Unit and component tests (FE-07). The browser flows are covered by Playwright (`npm run e2e`).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    setupFiles: ['test/setup.js'],
    include: ['test/**/*.test.{js,jsx}'],
    css: false,
    restoreMocks: true,
    unstubGlobals: true,
    coverage: {
      provider: 'v8',
      reporter: ['text-summary', 'text'],
      // The parts of the app that carry logic a patient's safety depends on: the API client, the speech helpers and the
      // assessment screens. Styled-component declarations hold no logic and are left out of the figures.
      include: ['src/api/**', 'src/lib/**', 'src/features/assessment/**'],
      exclude: ['**/*.styles.js', '**/styles.js'],
      thresholds: { lines: 70, statements: 70, functions: 70, branches: 60 },
    },
  },
})
