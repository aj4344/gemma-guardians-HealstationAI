// QA-04: "Report a problem with this assessment". The worker sees the symptom text as it will be kept (phone numbers
// removed), edits out names, and the report is kept on the device for the medical officer, with no case number.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    text: 'Mild headache for two days, call 98765 43210',
    button: 'Report a problem with this assessment',
    category: 'The problem',
    tooLow: 'The urgency is too low',
    send: 'Send report',
    saved: /kept on this device for the medical officer for 90 days/,
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    text: 'दो दिन से हल्का सिरदर्द, फोन 98765 43210',
    button: 'इस आकलन में समस्या बताएं',
    category: 'समस्या',
    tooLow: 'तात्कालिकता बहुत कम है',
    send: 'रिपोर्ट भेजें',
    saved: /चिकित्सा अधिकारी के लिए इसी डिवाइस पर 90 दिन/,
  },
  mr: {
    pick: /मराठी/,
    accept: /मला समजले/,
    go: /ट्राइएज मूल्यांकन मिळवा/,
    text: 'दोन दिवसांपासून सौम्य डोकेदुखी, फोन 98765 43210',
    button: 'या मूल्यांकनातील समस्या कळवा',
    category: 'समस्या',
    tooLow: 'तातडी खूप कमी आहे',
    send: 'अहवाल पाठवा',
    saved: /वैद्यकीय अधिकाऱ्यासाठी याच डिव्हाइसवर 90 दिवस/,
  },
}

async function assess(page, language) {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(language.text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('problem-report')).toBeVisible()
}

const reports = async (page) => (await (await page.request.get('/api/v2/quality/problem-reports')).json()).reports

for (const [code, language] of Object.entries(LANGUAGES)) {
  test(`a problem report is previewed, edited, saved and described in ${code}`, async ({ page }) => {
    await assess(page, language)
    const before = (await reports(page)).length

    await page.getByRole('button', { name: language.button }).click()
    await expect(page.getByLabel(language.category)).toBeVisible()
    const symptoms = page.locator('[data-testid="problem-report"] textarea').first()
    await expect(symptoms).not.toHaveValue(/98765/) // the phone number was removed before the worker saw it
    await expect(symptoms).toHaveValue(/\[removed\]/)

    await page.getByLabel(language.category).selectOption({ label: language.tooLow })
    await symptoms.fill('headache, worker edited this text')
    await page.getByRole('button', { name: language.send }).click()
    await expect(page.getByTestId('problem-report-saved')).toContainText(language.saved)

    const kept = await reports(page)
    expect(kept).toHaveLength(before + 1)
    const latest = kept.find((r) => r.snapshot.inputs.symptoms === 'headache, worker edited this text')
    expect(latest.category).toBe('urgency_too_low')
    expect(JSON.stringify(latest)).not.toMatch(/98765|case_id|assessment_id/)

    // Nothing about the patient is left in the browser (PRIV-07).
    const stored = await page.evaluate(() => ({ local: localStorage.length, session: sessionStorage.length }))
    expect(stored).toEqual({ local: 0, session: 0 })
  })
}

test('cancelling a report keeps nothing', async ({ page }) => {
  const language = LANGUAGES.en
  await assess(page, language)
  const before = (await reports(page)).length
  await page.getByRole('button', { name: language.button }).click()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByRole('button', { name: language.button })).toBeVisible()
  expect(await reports(page)).toHaveLength(before)
})
