import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  use: { baseURL: 'http://127.0.0.1:4173', ...devices['Desktop Chrome'],
    channel: process.env.SMARTCAMPUS_PLAYWRIGHT_CHANNEL ?? undefined },
  webServer: process.env.SMARTCAMPUS_EXTERNAL_VITE ? undefined : {
    command: 'node ./node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4173',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: false,
    timeout: 30_000,
  },
})
