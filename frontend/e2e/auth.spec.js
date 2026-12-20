// Signing in to a PHC hub and unlocking a PIN-protected device, through the real UI and backend (IAM-02, IAM-04).
// The hub and the PIN device run as their own servers (playwright.config.js, scripts/e2e_server.py).
import { expect, test } from '@playwright/test'

const base = Number(process.env.E2E_PORT || 8021)
const HUB = `http://127.0.0.1:${base + 1}`
const PIN_DEVICE = `http://127.0.0.1:${base + 2}`
const PASSWORD = 'e2e-test-passphrase'
const PIN = '4821'

async function chooseLanguage(page, name = /English/) {
  await page.goto('/')
  await page.getByRole('button', { name }).click()
}

async function signIn(page, username, password = PASSWORD) {
  await page.getByLabel(/Username|उपयोगकर्ता नाम/).fill(username)
  await page.getByLabel(/Password|पासवर्ड/).fill(password)
  await page.getByRole('button', { name: /^Sign in$|^साइन इन$/ }).click()
}

async function acceptDisclaimer(page) {
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

test.beforeEach(async ({ page }) => {
  page.consoleErrors = []
  page.on('console', (message) => {
    // Refused requests (401, 423) are logged by the browser itself; these tests provoke them on purpose.
    if (message.type() === 'error' && !/Failed to load resource/.test(message.text())) page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test.describe('PHC hub', () => {
  test.use({ baseURL: HUB })

  test('a worker signs in, assesses a patient and signs out; nothing is kept in the browser', async ({ page }) => {
    await chooseLanguage(page)
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(page.getByRole('link', { name: /Call 108 now/ })).toBeVisible() // an emergency never needs a password

    await signIn(page, 'asha.sunita', 'not-the-password')
    await expect(page.getByRole('alert')).toContainText(/not correct/)
    await signIn(page, 'asha.sunita')
    await expect(page.getByText('Signed in as asha.sunita')).toBeVisible()
    await acceptDisclaimer(page)

    await page.locator('textarea').first().fill('Crushing chest pain with sweating for 20 minutes')
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click() // creates a case: needs the CSRF header
    await expect(page.getByText('HIGH URGENCY:')).toBeVisible()

    const stored = await page.evaluate(async () => ({
      local: Object.keys(localStorage),
      session: Object.keys(sessionStorage),
      databases: (await indexedDB.databases?.())?.length ?? 0,
      readableCookies: document.cookie, // the session cookie is HttpOnly: the page cannot see it
    }))
    expect(stored).toEqual({ local: [], session: [], databases: 0, readableCookies: '' })

    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(page.getByText('HIGH URGENCY:')).toHaveCount(0) // the patient is gone from the screen
    expect((await page.request.get('/api/v2/auth/me')).ok()).toBeTruthy()
    expect((await (await page.request.get('/api/v2/auth/me')).json()).authenticated).toBe(false)
  })

  test('when the session ends in the middle of a visit the patient leaves the screen', async ({ page, context }) => {
    await chooseLanguage(page)
    await signIn(page, 'asha.sunita')
    await acceptDisclaimer(page)
    await page.locator('textarea').first().fill('Mild cough for two days')
    await context.clearCookies() // as if the session had timed out on the server
    await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(page.getByText(/session ended/)).toBeVisible()
    await signIn(page, 'dr.rao') // someone else takes the tablet
    await expect(page.locator('textarea').first()).toHaveValue('')
  })

  test('the sign-in screen and its errors are in the chosen language', async ({ page }) => {
    await chooseLanguage(page, /हिंदी/)
    await expect(page.getByRole('heading', { name: 'साइन इन करें' })).toBeVisible()
    await signIn(page, 'asha.sunita', 'galat-password-12')
    await expect(page.getByRole('alert')).toContainText(/सही नहीं/)
  })

  test('an admin gets account administration, not patient records', async ({ page }) => {
    await chooseLanguage(page)
    await signIn(page, 'phc.admin')
    await expect(page.getByRole('heading', { name: 'Administrator account' })).toBeVisible()
    await expect(page.locator('textarea')).toHaveCount(0)
    expect((await page.request.get('/api/v2/cases/' + 'a'.repeat(32))).status()).toBe(403)
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })
})

test.describe('device with a PIN', () => {
  test.use({ baseURL: PIN_DEVICE })

  test('the app asks for the PIN, locks on request, and a visit survives the lock', async ({ page }) => {
    await chooseLanguage(page)
    await expect(page.getByRole('dialog', { name: 'App locked' })).toBeVisible()
    await page.getByLabel('PIN').fill('0000')
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByRole('alert')).toContainText(/not correct/)

    await page.getByLabel('PIN').fill(PIN)
    await page.getByRole('button', { name: 'Unlock' }).click()
    await acceptDisclaimer(page)
    await page.locator('textarea').first().fill('Fever and cough since yesterday')

    await page.getByRole('button', { name: 'Lock', exact: true }).click()
    await expect(page.getByRole('dialog', { name: 'App locked' })).toBeVisible()
    expect((await (await page.request.get('/api/v2/auth/me')).json()).authenticated).toBe(false)
    await expect(page.locator('[inert]')).toHaveCount(1) // behind the lock the app cannot be reached by keyboard or screen reader

    await page.getByLabel('PIN').fill(PIN)
    await page.getByRole('button', { name: 'Unlock' }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('textarea').first()).toHaveValue('Fever and cough since yesterday')
  })
})
