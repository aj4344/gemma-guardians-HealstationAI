// The app shell (FE-04): the app can be installed, and opens with no network. What the device keeps for that is
// the app's own files and nothing else (PRIV-07).
import { expect, test } from '@playwright/test'
import { agree, SHELL_FILES, storageSnapshot } from './support.js'

const pngSize = (bytes) => ({ width: bytes.readUInt32BE(16), height: bytes.readUInt32BE(20) })

async function workerIsInControl(page) {
  await page.evaluate(() => navigator.serviceWorker.ready)
  await page.reload() // the first load is not controlled by a worker that was installed after it
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true)
}

test('the page declares a manifest and a theme colour, and the manifest\'s icons are real pictures of the size it says', async ({ page, request }) => {
  await page.goto('/')
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href', '/manifest.webmanifest')
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute('content', '#2b6cb0')

  const response = await request.get('/manifest.webmanifest')
  expect(response.status()).toBe(200)
  expect(response.headers()['content-type']).toMatch(/manifest\+json|application\/json/)
  const manifest = await response.json()
  expect(manifest).toMatchObject({ name: 'HealStation AI', start_url: '/', scope: '/', display: 'standalone' })
  expect(manifest.icons.map((icon) => icon.purpose)).toEqual(expect.arrayContaining(['any', 'maskable']))
  for (const icon of manifest.icons) {
    const picture = await request.get(icon.src)
    expect(picture.status(), icon.src).toBe(200)
    expect(picture.headers()['content-type']).toBe('image/png')
    const [width, height] = icon.sizes.split('x').map(Number)
    expect(pngSize(await picture.body()), icon.src).toEqual({ width, height })
  }
  expect(manifest.icons.some((icon) => icon.sizes === '192x192')).toBe(true)
  expect(manifest.icons.some((icon) => icon.sizes === '512x512')).toBe(true)
})

test('the worker is served so that an update is noticed', async ({ request }) => {
  const worker = await request.get('/sw.js')
  expect(worker.status()).toBe(200)
  expect(worker.headers()['cache-control']).toBe('no-cache')
  expect(worker.headers()['content-type']).toMatch(/javascript/)
  expect((await request.get('/')).headers()['cache-control']).toBe('no-cache')
})

test('after one visit online the app opens with no network at all', async ({ page, context }) => {
  await page.goto('/')
  await workerIsInControl(page)
  await context.setOffline(true)
  await page.reload()
  await expect(page.getByRole('button', { name: /English/ })).toBeVisible() // the language screen came from the device
  // Offline the app still runs: the notice and the intake screen open, and say so about the model.
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
})

test('a visit leaves nothing but the app\'s own files on the device, and the API is never cached', async ({ page }) => {
  await page.goto('/')
  await workerIsInControl(page)
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await page.locator('textarea').first().fill('Crushing chest pain with sweating, SENTINEL-PWA-7731')
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()

  expect(await storageSnapshot(page)).toEqual({ local: [], session: [], databases: [], cachedOutsideShell: [], otherWorkers: 0, cookies: '' })

  // Look inside, not only at the paths: the sentinel is in no cached body either.
  const bodies = await page.evaluate(async () => {
    const texts = []
    for (const name of await caches.keys()) {
      const cache = await caches.open(name)
      for (const request of await cache.keys()) {
        const response = await cache.match(request)
        if (/text|javascript|json|xml/.test(response.headers.get('content-type') || '')) texts.push(await response.text())
      }
    }
    return { count: texts.length, leaked: texts.some((text) => text.includes('SENTINEL-PWA-7731')) }
  })
  expect(bodies.count).toBeGreaterThan(0) // the shell really is cached
  expect(bodies.leaked).toBe(false)
})

test('the cached paths are all the shell\'s own', async ({ page }) => {
  await page.goto('/')
  await workerIsInControl(page)
  const paths = await page.evaluate(async () => {
    const found = []
    for (const name of await caches.keys()) for (const request of await (await caches.open(name)).keys()) found.push(new URL(request.url).pathname)
    return found
  })
  expect(paths).toContain('/')
  expect(paths.some((path) => path.startsWith('/assets/'))).toBe(true)
  for (const path of paths) expect(path).toMatch(SHELL_FILES)
})

test('closing the page still erases the visit while the worker is in control (PRIV-07)', async ({ page, request }) => {
  const cases = []
  page.on('response', async (response) => {
    if (response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/v2/cases') cases.push((await response.json()).case_id)
  })
  await page.goto('/')
  await workerIsInControl(page)
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await page.locator('textarea').first().fill('Mild headache for two days')
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
  expect((await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(200)

  // A worker that had to be woken for the erase sent as the page closes would lose it: the API is routed around it.
  await page.goto('about:blank')
  await expect.poll(async () => (await request.get(`/api/v2/cases/${cases[0]}`)).status()).toBe(404)
})
