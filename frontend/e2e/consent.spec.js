// PRIV-05: the patient hears a notice and agrees before the full assessment; an emergency does not wait for it.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

async function startConsultation(page, { language = /English/, accept = /I Understand/ } = {}) {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

test.beforeEach(async ({ page }) => {
  page.consoleErrors = []
  page.on('console', (message) => {
    // The server answers 409 CONSENT_REQUIRED on purpose; the browser logs every such status.
    if (message.type() === 'error' && !/status of 409/.test(message.text())) page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test('a mild complaint is not assessed until the patient has agreed, and nothing is kept meanwhile', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild headache for two days')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText(/Record the patient's consent before the full assessment/)).toBeVisible()
  await expect(page.getByText('MEDIUM URGENCY:')).toHaveCount(0)
  const box = page.getByRole('checkbox', { name: /read this notice/ })
  await expect(box).toHaveAttribute('aria-invalid', 'true') // the box is flagged, not just the message

  await agree(page)
  await expect(box).toHaveAttribute('aria-invalid', 'false')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
})

test('an emergency is assessed at once without consent, and the screen says so', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Crushing chest pain with sweating for 20 minutes')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  await expect(page.getByText(/assessed without consent because it is an emergency/)).toBeVisible()
})

test('the notice is read in the patient\'s language and is marked as a draft', async ({ page }) => {
  await startConsultation(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
  await expect(page.getByTestId('consent')).toContainText('प्रारूप') // draft wording, not yet reviewed
  await page.getByRole('button', { name: /मरीज़ को सूचना पढ़कर सुनाएँ/ }).click()
  await expect(page.getByText('HealStation AI आपकी जानकारी का उपयोग कैसे करता है')).toBeVisible()
  await expect(page.getByText(/7 दिन बाद अपने आप मिट जाती है/)).toBeVisible() // this installation's retention period
})

test('a new visit starts without the previous patient\'s agreement', async ({ page }) => {
  await startConsultation(page)
  await agree(page)
  await page.locator('textarea').first().fill('Mild headache for two days')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()

  await page.getByRole('button', { name: /Start New Consultation/ }).click()
  await expect(page.getByRole('checkbox', { name: /read this notice/ })).not.toBeChecked()
})
