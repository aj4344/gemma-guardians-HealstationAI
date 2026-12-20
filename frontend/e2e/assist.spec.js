// The AI's observations on pictures (IMGX-08, IMGX-09). The assist is off in this suite, as it is by default, so the
// server's own answer is "enabled: false"; the display of what it says is checked against a stubbed response.
import { execFileSync } from 'node:child_process'
import { expect, test } from '@playwright/test'

const python = process.env.PYTHON || 'python'
const LABEL = {
  en: 'AI observations — not a diagnosis — requires clinician/radiologist review',
  hi: 'एआई की टिप्पणियाँ — निदान नहीं — चिकित्सक/रेडियोलॉजिस्ट द्वारा समीक्षा आवश्यक',
}

const makeBytes = (code) => execFileSync(python, ['-W', 'ignore', '-c', code], { cwd: '..', maxBuffer: 64 * 1024 * 1024 })
const photo = () =>
  makeBytes(
    `import io, sys, numpy as np; from PIL import Image, ImageFilter
a = np.random.default_rng(2).integers(90, 170, (480, 640, 3), dtype=np.uint8)
b = io.BytesIO(); Image.fromarray(a).filter(ImageFilter.GaussianBlur(2)).save(b, 'JPEG', quality=88); sys.stdout.buffer.write(b.getvalue())`,
  )
const study = () =>
  makeBytes(`import sys; sys.path.insert(0, '.'); from tests import dicom_helpers as h; sys.stdout.buffer.write(h.series_zip(12, size=96))`)

async function start(page, { language = /English/, accept = /I Understand/ } = {}) {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

// Answers the assist endpoint the way an enabled server would: the label in the language the page asked for.
async function stubAssist(page, itemsFor) {
  const uploads = []
  page.on('response', async (response) => {
    if (response.request().method() === 'POST' && /\/attachments$/.test(response.url())) uploads.push((await response.json()).attachment_id)
  })
  await page.route('**/api/v2/cases/*/assist', (route) => {
    const language = (route.request().headers()['accept-language'] || 'en').slice(0, 2)
    route.fulfill({
      json: { enabled: true, label: LABEL[language] || LABEL.en, pending: 0, items: itemsFor(uploads.at(-1), language) },
    })
  })
}

const note = (source, flags, observations) => ({
  source,
  attachment_id: source.split(':').pop().split('-')[0],
  kind: source.startsWith('dicom') ? 'scan' : 'photo',
  observations,
  urgent_flags: flags,
  quality_issues: [],
  confidence: 0.5,
  label: LABEL.en,
})

test.beforeEach(async ({ page }) => {
  page.consoleErrors = []
  page.on('console', (message) => {
    if (message.type() === 'error' && !/Failed to load resource/.test(message.text())) page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test('with the assist off, nothing about the AI looking at a picture is shown', async ({ page }) => {
  await start(page)
  const answered = page.waitForResponse((response) => /\/assist$/.test(response.url()))
  await page.locator('input[type=file]').first().setInputFiles({ name: 'arm.jpg', mimeType: 'image/jpeg', buffer: photo() })
  await expect(page.locator('[data-state="ready"]')).toHaveCount(1, { timeout: 60_000 })
  expect(await (await answered).json()).toMatchObject({ enabled: false, items: [], pending: 0 })
  await expect(page.getByTestId('assist-notes')).toHaveCount(0)
  await expect(page.getByTestId('assist-pending')).toHaveCount(0)
})

test('an observation on a photo is shown under the label, with its warning flag', async ({ page }) => {
  await stubAssist(page, (id) => [
    note(`image:${id}`, [{ flag: 'possible_bleed', text: 'possible bleeding', urgency: 'high' }], ['Dark red area on the forearm']),
  ])
  await start(page)
  await page.locator('input[type=file]').first().setInputFiles({ name: 'arm.jpg', mimeType: 'image/jpeg', buffer: photo() })
  const notes = page.getByTestId('assist-notes')
  await expect(notes).toContainText(LABEL.en)
  await expect(notes).toContainText('Dark red area on the forearm')
  await expect(page.getByTestId('assist-flag')).toHaveText('⚠ possible bleeding')
  // Once the AI looks at pictures the page must stop saying it does not.
  await expect(page.getByText(/It is not validated and cannot rule anything out/)).toBeVisible()
  await expect(page.getByText(/does not look at them yet/)).toHaveCount(0)
})

test('the label is shown in the worker\'s language', async ({ page }) => {
  await stubAssist(page, (id) => [note(`image:${id}`, [], ['लाल निशान'])])
  await start(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
  await page.locator('input[type=file]').first().setInputFiles({ name: 'arm.jpg', mimeType: 'image/jpeg', buffer: photo() })
  await expect(page.getByTestId('assist-notes')).toContainText(LABEL.hi)
})

test('observations on a scan appear with its series, and a picture still being read says so', async ({ page }) => {
  let reads = 0
  const uploads = []
  page.on('response', async (response) => {
    if (response.request().method() === 'POST' && /\/attachments$/.test(response.url())) uploads.push((await response.json()).attachment_id)
  })
  await page.route('**/api/v2/cases/*/assist', (route) => {
    const waiting = reads++ === 0
    route.fulfill({
      json: {
        enabled: true,
        label: LABEL.en,
        pending: waiting ? 1 : 0,
        items: waiting ? [] : [note(`dicom:${uploads.at(-1)}-0`, [{ flag: 'possible_fracture', text: 'possible fracture', urgency: 'medium' }], ['Irregular line in the left rib'])],
      },
    })
  })
  await start(page)
  await page.locator('input[type=file]').first().setInputFiles({ name: 'study.zip', mimeType: 'application/zip', buffer: study() })
  await expect(page.getByTestId('scan-series')).toBeVisible({ timeout: 60_000 })
  await expect(page.getByTestId('assist-pending')).toHaveText('The AI is looking at the pictures…')
  const notes = page.getByTestId('scan-series').getByTestId('assist-notes')
  await expect(notes).toContainText('Irregular line in the left rib', { timeout: 15_000 })
  await expect(notes).toContainText(LABEL.en)
  await expect(page.getByTestId('assist-pending')).toHaveCount(0)
})
