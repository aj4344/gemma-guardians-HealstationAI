import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { defineConfig } from '@playwright/test'

// End-to-end tests run against the real backend serving the built UI (`npm run build` first),
// with no AI model reachable, so assessments take the deterministic rules-based path and the
// suite runs the same offline, on any machine.
const port = Number(process.env.E2E_PORT || 8021)
const hubPort = port + 1
const pinPort = port + 2
const ttsPort = port + 3
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'healstation-e2e-'))

function server({ name, port: listenOn, script = ['api.py'], env = {} }) {
  return {
    command: `${process.env.PYTHON || 'python'} ${script.join(' ')}`,
    cwd: '..',
    url: `http://127.0.0.1:${listenOn}/api/v2/health/live`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      API_PORT: String(listenOn),
      DATA_DIR: path.join(scratch, name, 'data'),
      KEK_FILE: path.join(scratch, name, 'kek.key'),
      KEK_USE_KEYRING: 'false',
      LOCAL_TTS_ENABLED: 'false',
      LOG_LEVEL: 'warning',
      // Nothing listens here: the assessment falls back to the rules, deterministically.
      OLLAMA_BASE_URL: 'http://127.0.0.1:9',
      FRONTEND_DIST_DIR: path.resolve('dist'),
      ...env,
    },
  }
}

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: 'retain-on-failure',
    // Use a browser that is already installed (CI runners and the build container) instead of downloading one.
    // The fake microphone lets the voice flow record real audio without a device or a permission prompt.
    launchOptions: {
      args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
      ...(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {}),
    },
    permissions: ['microphone'],
  },
  // The same backend, started three ways: an ordinary single device (most tests), a PHC hub with accounts and a
  // single device with a PIN (e2e/auth.spec.js) and a single device with a (stand-in) offline voice
  // (e2e/speech.spec.js). Each has its own data and key.
  webServer: [
    server({ name: 'single', port }),
    server({
      name: 'hub',
      port: hubPort,
      script: ['scripts/e2e_server.py', 'hub'],
      env: { DEPLOYMENT_MODE: 'hub', KEK_AUTO_CREATE: 'true', ALLOW_INSECURE_LAN: 'true' },
    }),
    server({ name: 'pin', port: pinPort, script: ['scripts/e2e_server.py', 'pin'] }),
    server({
      name: 'tts',
      port: ttsPort,
      script: ['scripts/e2e_server.py', 'tts'],
      env: { LOCAL_TTS_ENABLED: 'true' },
    }),
  ],
})
