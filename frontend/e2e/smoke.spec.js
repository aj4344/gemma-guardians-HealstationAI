// Smoke test of the whole worker journey through the real UI and the real backend.
// It pins behaviour that must survive the FE-01 restructuring: nothing here may change when files move.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)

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
    if (message.type() === 'error') page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test('an emergency in English is flagged HIGH at once and the visit can be reset', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Crushing chest pain with sweating for 20 minutes')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  await expect(page.getByText(/Emergency safety alert: possible cardiac/)).toBeVisible()
  // The alert's own text says to call; the first-aid guides (CASE-05) say it again in their own words.
  await expect(page.getByText(/Emergency safety alert: possible cardiac[\s\S]*Call 108 now/)).toBeVisible()

  await page.getByRole('button', { name: /Start New Consultation/ }).click()
  await expect(page.locator('textarea').first()).toHaveValue('')
  await expect(page.getByText('HIGH URGENCY:')).toHaveCount(0)
})

test('an emergency in Hindi gets a Hindi alert', async ({ page }) => {
  await startConsultation(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
  await page.locator('textarea').first().fill('मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है')
  await page.getByRole('button', { name: /ट्राइएज मूल्यांकन प्राप्त करें/ }).click()

  await expect(page.getByText('अत्यधिक तात्कालिकता:')).toBeVisible() // FE-02: the urgency banner is localized
  await expect(page.getByText('HIGH URGENCY:')).toHaveCount(0)
  await expect(page.getByText(/आपातकालीन सुरक्षा चेतावनी/)).toBeVisible()
})

test('without an AI model a mild complaint is assessed by the rules and is never reported as low', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild headache for two days')
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
  await expect(page.getByText('LOW URGENCY:')).toHaveCount(0)
  // RES-07: the result says why no AI reasoning is behind it
  await expect(page.getByTestId('model-offline')).toContainText('The AI model was not available')
})

test('the model-offline notice and the urgency banner are in Marathi for a Marathi visit', async ({ page }) => {
  await startConsultation(page, { language: /मराठी/, accept: /मला समजले/ })
  await page.locator('textarea').first().fill('दोन दिवसांपासून सौम्य डोकेदुखी')
  await agree(page)
  await page.getByRole('button', { name: /ट्राइएज मूल्यांकन मिळवा/ }).click()
  await expect(page.getByTestId('model-offline')).toContainText('AI मॉडेल उपलब्ध नव्हते')
  await expect(page.getByText('मध्यम तातडी:')).toBeVisible()
})

test('a critical vital sign raises a mild complaint to HIGH', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild headache')
  await page.getByPlaceholder(/BP: 140\/90/).fill('Oxygen: 82%')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  await expect(page.getByText(/critical vital signs/i).first()).toBeVisible()
  // …and the reason says it came from the vitals the worker entered (FUS-03).
  await expect(page.getByTestId('reason-source').filter({ hasText: 'vitals' }).first()).toBeVisible()
})

test('the assessment button stays disabled until there is something to assess', async ({ page }) => {
  await startConsultation(page)
  const button = page.getByRole('button', { name: /Get Triage Assessment/ })
  await expect(button).toBeDisabled()
  await page.locator('textarea').first().fill('cough')
  await expect(button).toBeEnabled()
})

test('a selected photo shows as a file card and can be removed', async ({ page }) => {
  await startConsultation(page)
  await expect(page.getByText('0/8 files')).toBeVisible()
  await page.locator('#file-upload').setInputFiles({ name: 'wound.png', mimeType: 'image/png', buffer: TINY_PNG })

  await expect(page.getByText('wound.png')).toBeVisible()
  await expect(page.getByText('1/8 files')).toBeVisible()
  await page.getByRole('button', { name: /Remove: wound\.png/ }).click()
  await expect(page.getByText('wound.png')).toHaveCount(0)
  await expect(page.getByText('0/8 files')).toBeVisible()
})

test('the app says plainly that the AI model is offline while the safety rules still work', async ({ page }) => {
  await startConsultation(page)
  // The suite runs with no model reachable: the badge must not claim "AI ready" (INV-8).
  await expect(page.getByText(/AI model offline — safety rules only/)).toBeVisible()
  await expect(page.getByText(/Local AI ready/)).toHaveCount(0)
})
