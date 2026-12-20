// A CT study in a visit: it is de-identified, shown in a viewer with window presets and scrolling, and exported
// without identifying anything (IMGX-06, IMGX-07, INV-7, PRIV-07).
import { execFileSync } from 'node:child_process'
import { expect, test } from '@playwright/test'

// The same synthetic study the backend tests use. It carries deliberate "patient" details in its headers.
function ctStudy(slices = 20) {
  const code = `import sys; sys.path.insert(0, '.'); from tests import dicom_helpers as h; sys.stdout.buffer.write(h.series_zip(${slices}, size=96))`
  return execFileSync(process.env.PYTHON || 'python', ['-W', 'ignore', '-c', code], { cwd: '..', maxBuffer: 64 * 1024 * 1024 })
}

async function startConsultation(page) {
  await page.goto('/')
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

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

async function attachStudy(page) {
  await page.locator('input[type=file]').first().setInputFiles({ name: 'Ramesh_head_ct.zip', mimeType: 'application/zip', buffer: ctStudy() })
  await expect(page.locator('[data-state="ready"]')).toHaveCount(1, { timeout: 60_000 })
}

test('a CT study is shown de-identified, with windows and scrolling, and exports without identifiers', async ({ page }) => {
  await startConsultation(page)
  await attachStudy(page)

  const viewer = page.getByTestId('scan-series')
  await expect(viewer).toBeVisible()
  await expect(viewer.getByRole('heading')).toContainText('CT')
  const picture = viewer.locator('img')
  await expect(picture).toHaveJSProperty('complete', true)
  expect(await picture.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0)

  // A head scan opens in the brain window; the worker can switch window and scroll through the images.
  await expect(viewer.getByRole('button', { name: 'Brain' })).toHaveAttribute('aria-pressed', 'true')
  await expect(picture).toHaveAttribute('src', /window=brain/)
  await viewer.getByRole('button', { name: 'Bone' }).click()
  await expect(picture).toHaveAttribute('src', /window=bone/)
  await expect(viewer.getByRole('status')).toContainText('Image 1 of 16')
  await viewer.getByRole('button', { name: 'Next image' }).click()
  await expect(viewer.getByRole('status')).toContainText('Image 2 of 16')
  await expect(picture).toHaveAttribute('src', /slices\/1\?/)
  await viewer.getByRole('slider').fill('9')
  await expect(viewer.getByRole('status')).toContainText('Image 10 of 16')

  // The picture and the export are de-identified: no identifier in the page, the export is a ZIP.
  await expect(page.locator('body')).not.toContainText('SENTINEL')
  // (The worker's own upload list still shows the file name they picked; the viewer and the server never do.)
  await expect(viewer).not.toContainText('Ramesh')
  const href = await viewer.getByRole('link', { name: 'Download de-identified images' }).getAttribute('href')
  const exported = await page.request.get(href)
  expect(exported.status()).toBe(200)
  expect(exported.headers()['content-type']).toBe('application/zip')
  expect(exported.headers()['cache-control']).toBe('no-store')
  const body = await exported.body()
  expect(body.subarray(0, 2).toString()).toBe('PK')
  expect(body.includes(Buffer.from('SENTINEL'))).toBe(false)

  // PRIV-07: nothing about the scan is kept in the browser.
  const stored = await page.evaluate(async () => ({
    local: Object.keys(localStorage).length,
    session: Object.keys(sessionStorage).length,
    databases: (await indexedDB.databases?.())?.length ?? 0,
    caches: (await caches.keys()).length,
  }))
  expect(stored).toEqual({ local: 0, session: 0, databases: 0, caches: 0 })
})

test('the viewer shows the study in Hindi and goes away when the visit ends', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /हिंदी/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /मैं समझता हूं/ }).click()
  await attachStudy(page)
  const viewer = page.getByTestId('scan-series')
  await expect(viewer.getByRole('button', { name: 'मस्तिष्क' })).toBeVisible()
  await expect(viewer.getByRole('link', { name: 'पहचान-रहित तस्वीरें डाउनलोड करें' })).toBeVisible()

  await page.getByRole('button', { name: /विज़िट समाप्त/ }).click()
  await expect(page.getByTestId('scan-series')).toHaveCount(0)
})
