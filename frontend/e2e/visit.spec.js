// A whole visit through the real UI and the real v2 backend: uploads, voice, the emergency banner and what
// happens to the patient's data when the visit ends (FE-03, PRIV-07).
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)
const DEVANAGARI = /[\u0900-\u097F]/

async function startConsultation(page, { language = /English/, accept = /I Understand/ } = {}) {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

// Remembers the id of every case the page creates, so a test can ask the server what became of it.
function trackCases(page) {
  const ids = []
  page.on('response', async (response) => {
    if (response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v2/cases') {
      ids.push((await response.json()).case_id)
    }
  })
  return ids
}

const attachmentsOf = async (request, caseId) =>
  (await (await request.get(`/api/v2/cases/${caseId}/attachments`)).json()).attachments

test.beforeEach(async ({ page }) => {
  page.consoleErrors = []
  page.on('console', (message) => {
    // Chromium reports every non-2xx response as a console error; the tests below provoke refusals on purpose.
    if (message.type() === 'error' && !/Failed to load resource/.test(message.text())) page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test.describe('attachments', () => {
  test('a photo is uploaded, checked and attached, and can be removed from the server too', async ({ page, request }) => {
    const cases = trackCases(page)
    await startConsultation(page)
    await page.locator('#file-upload').setInputFiles({ name: 'wound.png', mimeType: 'image/png', buffer: TINY_PNG })

    const card = page.locator('[data-state]', { hasText: 'wound.png' })
    await expect(card).toHaveAttribute('data-state', 'ready')
    await expect(card.getByText(/Attached/)).toBeVisible()
    await expect(page.getByText(/Photos of the patient are attached/)).toBeVisible() // honest about what the AI does with photos
    expect(await attachmentsOf(request, cases[0])).toHaveLength(1)

    await page.getByRole('button', { name: /Remove: wound\.png/ }).click()
    await expect(page.getByText('wound.png')).toHaveCount(0)
    await expect.poll(async () => (await attachmentsOf(request, cases[0])).length).toBe(0)
  })

  test('a file of the wrong type is refused with a reason in the worker\'s language', async ({ page }) => {
    await startConsultation(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
    await page.locator('#file-upload').setInputFiles({ name: 'report.pdf', mimeType: 'application/pdf', buffer: Buffer.from('this is not a pdf') })

    const card = page.locator('[data-state]', { hasText: 'report.pdf' })
    await expect(card).toHaveAttribute('data-state', 'rejected')
    await expect(card.getByRole('alert')).toHaveText(DEVANAGARI)
    await expect(card.getByRole('button', { name: /फिर कोशिश करें/ })).toBeVisible()
  })

  test('an oversize file is refused before it is kept', async ({ page, request }) => {
    const cases = trackCases(page)
    await startConsultation(page)
    const png = Buffer.concat([Buffer.from('89504e470d0a1a0a', 'hex'), Buffer.alloc(16 * 1024 * 1024)])
    await page.locator('#file-upload').setInputFiles({ name: 'huge.png', mimeType: 'image/png', buffer: png })

    const card = page.locator('[data-state]', { hasText: 'huge.png' })
    await expect(card).toHaveAttribute('data-state', 'rejected')
    await expect(card.getByRole('alert')).toBeVisible()
    expect(await attachmentsOf(request, cases[0])).toHaveLength(0)
  })

  test('an upload that fails on the network can be retried', async ({ page }) => {
    await startConsultation(page)
    let attempts = 0
    await page.route('**/api/v2/cases/*/attachments', async (route) => {
      attempts += 1
      if (attempts === 1) await route.abort('failed')
      else await route.continue()
    })
    await page.locator('#file-upload').setInputFiles({ name: 'wound.png', mimeType: 'image/png', buffer: TINY_PNG })

    const card = page.locator('[data-state]', { hasText: 'wound.png' })
    await expect(card).toHaveAttribute('data-state', 'failed')
    await card.getByRole('button', { name: /Retry/ }).click()
    await expect(card).toHaveAttribute('data-state', 'ready')
  })

  test('removing a file while it uploads leaves nothing on the server', async ({ page, request }) => {
    const cases = trackCases(page)
    await startConsultation(page)
    await page.route('**/api/v2/cases/*/attachments', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 2000))
      await route.continue().catch(() => {})
    })
    await page.locator('#file-upload').setInputFiles({ name: 'wound.png', mimeType: 'image/png', buffer: TINY_PNG })
    await expect(page.locator('[data-state="uploading"]')).toBeVisible()
    await page.getByRole('button', { name: /Remove: wound\.png/ }).click()
    await expect(page.getByText('wound.png')).toHaveCount(0)

    await page.waitForTimeout(3500)
    expect(await attachmentsOf(request, cases[0])).toHaveLength(0)
  })
})

test.describe('emergency first', () => {
  test('an emergency found by the safety rules is on screen while the full assessment is still running', async ({ page }) => {
    await startConsultation(page)
    // Hold the job's progress stream back: the full assessment "takes a while".
    await page.route('**/api/v2/jobs/*/events', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 3000))
      await route.continue().catch(() => {})
    })
    await page.locator('textarea').first().fill('Crushing chest pain with sweating for 20 minutes')
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

    await expect(page.getByText('AI Doctor is Working')).toBeVisible()
    const banner = page.getByTestId('fast-path-banner')
    await expect(banner).toBeVisible()
    await expect(banner.getByText(/EMERGENCY — call 108 now/)).toBeVisible()
    await expect(banner.getByRole('link', { name: /Call 108/ })).toHaveAttribute('href', 'tel:108')
    await expect(page.getByText('HIGH URGENCY:')).toBeVisible({ timeout: 20_000 })
  })
})

test.describe('voice input', () => {
  const job = (transcript, fastPath) => ({
    job_id: 'b'.repeat(32),
    status: 'SUCCEEDED',
    stage: 'extracting',
    progress: 1,
    result: { transcript, fast_path: fastPath },
  })
  const transcript = (overrides) => ({
    text: 'pain in the chest and sweating',
    language: 'en',
    detected_language: 'en',
    low_confidence: false,
    language_mismatch: false,
    ...overrides,
  })
  const stubTranscription = async (page, body) => {
    await page.route('**/api/v2/cases/*/transcriptions', (route) =>
      route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({ attachment_id: 'a'.repeat(32), kind: 'audio', stage: 'QUARANTINED', job_id: 'b'.repeat(32) }),
      }),
    )
    await page.route(`**/api/v2/jobs/${'b'.repeat(32)}/events`, (route) =>
      route.fulfill({ status: 200, contentType: 'text/event-stream', body: `event: done\ndata: ${JSON.stringify(body)}\n\n` }),
    )
  }
  const record = async (page) => {
    await page.getByRole('button', { name: /Step 1/ }).click()
    await page.waitForTimeout(1200)
    await page.getByRole('button', { name: /Step 1/ }).click()
  }

  test('an unclear recording must be read and confirmed, and its danger signs show at once', async ({ page }) => {
    await startConsultation(page)
    await stubTranscription(
      page,
      job(transcript({ low_confidence: true }), {
        urgency: 'high',
        reasons: [{ text: 'Emergency safety alert: possible cardiac event', sources: ['typed'] }],
        emergency_action_block: { immediate_actions: ['Call 108 immediately.'], emergency_numbers: { ambulance: '108' } },
      }),
    )
    await record(page)

    await expect(page.getByTestId('fast-path-banner')).toBeVisible() // before the text is confirmed
    const editor = page.getByLabel('Transcription:')
    await expect(editor).toHaveValue('pain in the chest and sweating')
    await expect(page.getByText(/recording was not clear/)).toBeVisible()
    const assess = page.getByRole('button', { name: /Get Triage Assessment/ })
    await expect(assess).toBeDisabled()
    await expect(page.getByText(/confirm the text before the assessment/)).toBeVisible()

    await editor.fill('severe pain in the chest and sweating')
    await expect(assess).toBeEnabled() // correcting the text counts as reading it
    await assess.click()
    await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  })

  test('a recording in another language than selected asks the worker to check it', async ({ page }) => {
    await startConsultation(page)
    await stubTranscription(page, job(transcript({ text: 'सीने में दर्द', language_mismatch: true, detected_language: 'hi' }), { urgency: null }))
    await record(page)

    await expect(page.getByText(/another language \(हिंदी\)/)).toBeVisible()
    await expect(page.getByTestId('fast-path-banner')).toHaveCount(0) // no rule fired: no banner, and never "low"
    await page.getByRole('button', { name: /The text is correct/ }).click()
    await expect(page.getByRole('button', { name: /Get Triage Assessment/ })).toBeEnabled()
  })

  test('a recording that cannot be transcribed is reported and nothing is invented', async ({ page }) => {
    await startConsultation(page)
    await stubTranscription(page, {
      job_id: 'b'.repeat(32),
      status: 'FAILED',
      error: { code: 'AUDIO_NO_SPEECH', message_localized: 'No speech was heard in the recording.', retryable: false },
    })
    const dialog = page.waitForEvent('dialog')
    await record(page)
    const shown = await dialog
    expect(shown.message()).toBe('No speech was heard in the recording.')
    await shown.accept()
    await expect(page.getByLabel('Transcription:')).toHaveCount(0)
  })
})

test.describe('the end of a visit (PRIV-07)', () => {
  const storageSnapshot = (page) =>
    page.evaluate(async () => ({
      local: Object.keys(localStorage),
      session: Object.keys(sessionStorage),
      databases: (await indexedDB.databases()).map((db) => db.name),
      caches: await caches.keys(),
      workers: (await navigator.serviceWorker.getRegistrations()).length,
      cookies: document.cookie,
    }))

  test('no patient data is kept in the browser, and ending the visit erases it from the server', async ({ page, request }) => {
    const cases = trackCases(page)
    await startConsultation(page)
    await page.locator('textarea').first().fill('Crushing chest pain with sweating for 20 minutes')
    await page.getByPlaceholder(/BP: 140\/90/).fill('Oxygen: 82%')
    await page.locator('#file-upload').setInputFiles({ name: 'wound.png', mimeType: 'image/png', buffer: TINY_PNG })
    await expect(page.locator('[data-state="ready"]')).toBeVisible()
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
    await expect(page.getByText('HIGH URGENCY:')).toBeVisible()

    expect(await storageSnapshot(page)).toEqual({ local: [], session: [], databases: [], caches: [], workers: 0, cookies: '' })
    expect((await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(200)

    await page.getByRole('button', { name: /End visit & erase/ }).click()

    await expect(page.locator('textarea').first()).toHaveValue('')
    await expect(page.getByPlaceholder(/BP: 140\/90/)).toHaveValue('') // vital signs are cleared too
    await expect(page.getByText('HIGH URGENCY:')).toHaveCount(0)
    await expect(page.getByText('wound.png')).toHaveCount(0)
    await expect.poll(async () => (await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(404)
    expect(await storageSnapshot(page)).toEqual({ local: [], session: [], databases: [], caches: [], workers: 0, cookies: '' })
  })

  test('a visit left alone for 15 minutes is cleared and erased', async ({ page, request }) => {
    await page.clock.install()
    const cases = trackCases(page)
    await startConsultation(page)
    await page.locator('textarea').first().fill('Mild headache for two days')
    await agree(page)
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
    await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()

    await page.clock.fastForward('15:30')

    await expect(page.getByText(/cleared and erased after 15 minutes/)).toBeVisible()
    await expect(page.locator('textarea').first()).toHaveValue('')
    await expect(page.getByText('MEDIUM URGENCY:')).toHaveCount(0)
    await expect.poll(async () => (await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(404)
  })

  test('closing the page erases the visit', async ({ page, request }) => {
    const cases = trackCases(page)
    await startConsultation(page)
    await page.locator('textarea').first().fill('Mild headache for two days')
    await agree(page)
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
    await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
    expect((await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(200)

    await page.goto('about:blank')

    await expect.poll(async () => (await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(404)
  })
})
