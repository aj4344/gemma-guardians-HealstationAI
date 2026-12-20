// FUS-04: when the worker's words say "mild" and the measurements say "critical", the result uses the higher level
// and says which two sources disagreed, in the visit's language. The suite runs with no AI model.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    mild: 'Mild headache for two days',
    title: 'Information that does not agree',
    message: 'The description sounds mild',
    high: 'HIGH URGENCY:',
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    mild: 'दो दिन से हल्का सिरदर्द',
    title: 'जानकारी जो आपस में मेल नहीं खाती',
    message: 'विवरण हल्का लगता है',
    high: 'अत्यधिक तात्कालिकता:',
  },
  mr: {
    pick: /मराठी/,
    accept: /मला समजले/,
    go: /ट्राइएज मूल्यांकन मिळवा/,
    mild: 'दोन दिवसांपासून सौम्य डोकेदुखी',
    title: 'जुळत नसलेली माहिती',
    message: 'वर्णन सौम्य वाटते',
    high: 'अत्यंत तातडीचे:',
  },
}

async function visit(page, language, symptoms, vitals) {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(symptoms)
  if (vitals) await page.getByPlaceholder(/BP: 140\/90/).fill(vitals)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
}

for (const [code, language] of Object.entries(LANGUAGES)) {
  test(`mild words against a critical oxygen reading are flagged, in ${code}`, async ({ page }) => {
    await visit(page, language, language.mild, 'Oxygen: 82%')
    await expect(page.getByText(language.high)).toBeVisible() // the higher level is used
    const notice = page.getByTestId('conflict-notice')
    await expect(notice).toContainText(language.title)
    await expect(notice).toContainText(language.message)
  })
}

test('no notice when the words and the measurements agree, or the words say nothing about severity', async ({ page }) => {
  await visit(page, LANGUAGES.en, LANGUAGES.en.mild, 'Oxygen: 97%')
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
  await expect(page.getByTestId('conflict-notice')).toHaveCount(0)

  await visit(page, LANGUAGES.en, 'cough for two days', 'Oxygen: 82%')
  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  await expect(page.getByTestId('conflict-notice')).toHaveCount(0)
})
