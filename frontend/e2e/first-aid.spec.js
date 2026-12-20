// First aid while waiting for help (CASE-05): after a HIGH result the screen offers fixed, offline guidance —
// the guide for what the safety rules recognised first, every other guide one tap away, in the worker's language,
// marked a draft until a clinician is named. A result that is not HIGH shows none of it.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    heading: /While you wait for help/,
    draft: /not yet checked by a clinician/,
    cardiac: { text: 'Crushing chest pain with sweating for 20 minutes', title: /Chest pain or suspected heart attack/ },
    snake: { text: 'My brother was bitten by a snake on the leg', title: /Snakebite/ },
    mild: 'Mild headache for two days',
    all: /All first-aid guides/,
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    heading: /मदद आने तक/,
    draft: /अभी किसी चिकित्सक ने जांचा नहीं/,
    cardiac: { text: 'मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है', title: /सीने में दर्द या दिल का दौरा/ },
    mild: 'दो दिन से हल्का सिरदर्द',
    all: /सभी प्राथमिक उपचार गाइड/,
  },
  mr: {
    pick: /मराठी/,
    accept: /मला समजले/,
    go: /ट्राइएज मूल्यांकन मिळवा/,
    heading: /मदत येईपर्यंत/,
    draft: /अजून कोणत्याही डॉक्टरने तपासलेले नाही/,
    cardiac: { text: 'छातीत तीव्र दुखत आहे आणि खूप घाम येत आहे', title: /छातीत दुखणे किंवा हृदयविकाराचा झटका/ },
    mild: 'दोन दिवसांपासून सौम्य डोकेदुखी',
    all: /सर्व प्रथमोपचार मार्गदर्शिका/,
  },
}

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
  test(`a HIGH result in ${code} shows the matching guide first, marked a draft, with the full list one tap away`, async ({ page }) => {
    const panel = await assess(page, language, language.cardiac.text)
    const box = panel.getByTestId('first-aid')
    await expect(box).toBeVisible()
    await expect(box.getByRole('heading', { name: language.heading })).toBeVisible()
    await expect(box.getByTestId('first-aid-draft')).toContainText(language.draft)
    const guide = box.getByTestId('first-aid-cardiac')
    await expect(guide).toHaveAttribute('open', '')
    await expect(guide.getByText(language.cardiac.title)).toBeVisible()
    await expect(guide.locator('ol > li').first()).toContainText('108')
    // The rest of the library is there, closed, for a case the rules could not name.
    const all = box.getByTestId('first-aid-all')
    await expect(all).not.toHaveAttribute('open', '')
    await all.getByText(language.all).click()
    await expect(all.locator(':scope > details')).toHaveCount(15)
  })

  test(`a result that is not HIGH in ${code} offers no first aid`, async ({ page }) => {
    const panel = await assess(page, language, language.mild)
    await expect(panel.getByTestId('first-aid')).toHaveCount(0)
  })
}

test('the guide that opens first follows what the safety rules recognised', async ({ page }) => {
  const panel = await assess(page, LANGUAGES.en, LANGUAGES.en.snake.text)
  const box = panel.getByTestId('first-aid')
  await expect(box.getByTestId('first-aid-snakebite')).toHaveAttribute('open', '')
  // Only the recognised type is promoted to the top; the cardiac guide is in the closed list below.
  await expect(box.getByTestId('first-aid-cardiac')).toHaveCount(0)
  await expect(box.getByTestId('first-aid-snakebite')).toContainText('Do not cut the bite')
})

test('first aid leaves nothing in browser storage', async ({ page }) => {
  await assess(page, LANGUAGES.en, LANGUAGES.en.cardiac.text)
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))
  expect(stored.toLowerCase()).not.toContain('first')
  expect(stored.toLowerCase()).not.toContain('chest')
})
