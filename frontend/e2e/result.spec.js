// The result screen (CASE-02): a localized urgency banner, what to do now as a numbered list, why (with sources),
// and a way to call 108 when it is HIGH — in each language, for each urgency the rules can produce here.
// The suite runs with no AI model, so every result below comes from the safety rules and is deterministic.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    high: { text: 'Crushing chest pain with sweating for 20 minutes', label: 'HIGH URGENCY:' },
    medium: { text: 'Mild headache for two days', label: 'MEDIUM URGENCY:' },
    actions: 'What to do now',
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    high: { text: 'मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है', label: 'अत्यधिक तात्कालिकता:' },
    medium: { text: 'दो दिन से हल्का सिरदर्द', label: 'मध्यम तात्कालिकता:' },
    actions: 'अभी क्या करें',
  },
  mr: {
    pick: /मराठी/,
    accept: /मला समजले/,
    go: /ट्राइएज मूल्यांकन मिळवा/,
    high: { text: 'छातीत तीव्र दुखत आहे आणि खूप घाम येत आहे', label: 'अत्यंत तातडीचे:' },
    medium: { text: 'दोन दिवसांपासून सौम्य डोकेदुखी', label: 'मध्यम तातडी:' },
    actions: 'आता काय करावे',
  },
}

// Words that may appear untranslated: the product and model names, the emergency number, the clock.
const ALLOWED = /\b(AI|AM|PM|Gemma|HealStation|ASHA|BP|SpO2|bpm)\b/g

async function assess(page, language, text) {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('actions')).toBeVisible()
  return page.getByTestId('result-panel')
}

for (const [code, language] of Object.entries(LANGUAGES)) {
  for (const urgency of ['high', 'medium']) {
    test(`${urgency} result in ${code}: banner, numbered actions, reasons${urgency === 'high' ? ', call button' : ''}`, async ({ page }) => {
      const panel = await assess(page, language, language[urgency].text)
      await expect(panel.getByText(language[urgency].label)).toBeVisible()
      await expect(panel.getByTestId('actions')).toContainText(language.actions)
      expect(await panel.getByTestId('actions').locator('ol > li').count()).toBeGreaterThanOrEqual(1)
      // One numbered list of actions, not a duplicate of it; the first-aid guides (CASE-05) have lists of their own.
      await expect(panel.locator('ol:not([data-testid="first-aid"] ol)')).toHaveCount(1)
      if (urgency === 'high') {
        await expect(panel.locator('a[href="tel:108"]').first()).toBeVisible()
        await expect(panel.getByTestId('reason-source').first()).toBeVisible()
      } else {
        await expect(panel.locator('a[href="tel:108"]')).toHaveCount(0)
      }
      if (code !== 'en') {
        // A Hindi or Marathi screen must not fall back to English sentences (rules-only results included).
        const english = (await panel.innerText()).replace(ALLOWED, '').match(/[A-Za-z]{3,}/g) || []
        expect(english, `English words in the ${code} result`).toEqual([])
      }
    })
  }
}
