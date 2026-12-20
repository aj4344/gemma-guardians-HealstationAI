// CASE-06, CASE-07, CASE-09: the facility list. A result is a facility, never a named doctor; it says whether anybody
// has checked the list; and a travel time is called an estimate. The suite runs on the prototype list, which has not
// been checked, so every hospital shown must say so.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

test.use({ geolocation: { latitude: 18.5204, longitude: 73.8567 }, permissions: ['geolocation'] })

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    find: /Find Nearby Hospitals/,
    allow: /Allow Location/,
    byCity: /Search by city/,
    search: /^Search$/,
    city: 'City name (for example Pune, Delhi)',
    specialty: 'Specialty (for example cardiologist)',
    unchecked: /has not been checked/,
    notChecked: 'Not checked',
    away: /km away/,
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    find: /नज़दीकी अस्पताल खोजें/,
    allow: /स्थान की अनुमति दें/,
    byCity: /शहर से खोजें/,
    search: /^खोजें$/,
    city: 'शहर का नाम (जैसे पुणे, दिल्ली)',
    specialty: 'विशेषता (जैसे हृदय रोग विशेषज्ञ)',
    unchecked: /जांच नहीं हुई है/,
    notChecked: 'जांच नहीं हुई',
    away: /किमी दूर/,
  },
}

async function reachFacilities(page, language, text) {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('actions')).toBeVisible()
  await page.getByRole('button', { name: language.find }).click()
  await page.getByRole('button', { name: language.allow }).click()
  await expect(page.getByTestId('facility-list-notice')).toBeVisible()
}

for (const [code, language] of Object.entries(LANGUAGES)) {
  test(`facility list in ${code}: unchecked notice, facilities without doctors or ratings`, async ({ page }) => {
    await reachFacilities(page, language, code === 'en' ? 'Crushing chest pain with sweating for 20 minutes' : 'मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है')
    await expect(page.getByTestId('facility-list-notice')).toContainText(language.unchecked)

    // The worker's own city: the search is by name, and the answer is facilities that list the department.
    await page.getByRole('button', { name: language.byCity }).click()
    await page.getByPlaceholder(language.city).fill('Pune')
    await page.getByPlaceholder(language.specialty).fill('cardiologist')
    await page.getByRole('button', { name: language.search }).click()

    const cards = page.getByTestId('facility-card')
    await expect(cards.first()).toBeVisible()
    await expect(cards.filter({ hasText: 'Ruby Hall Clinic' })).toHaveCount(1)
    for (const card of await cards.all()) {
      await expect(card).toContainText(language.notChecked)
      await expect(card).toContainText(language.away)
      // Nothing the product cannot back up: no person, no rating, no review, no fee.
      await expect(card).not.toContainText(/\bDr\.?\s|rating|review|₹|fee/i)
      await expect(card.locator('svg[color="#FFD700"]')).toHaveCount(0)
    }
    // The list says where it came from and that its date is not known.
    await expect(page.getByTestId('facility-list-notice')).toContainText('HealStation prototype facility list')
  })
}

test('an unknown city is an honest empty answer, not a guess', async ({ page }) => {
  await reachFacilities(page, LANGUAGES.en, 'Crushing chest pain with sweating for 20 minutes')
  await page.getByRole('button', { name: LANGUAGES.en.byCity }).click()
  await page.getByPlaceholder(LANGUAGES.en.city).fill('Atlantis')
  await page.getByPlaceholder(LANGUAGES.en.specialty).fill('cardiologist')
  await page.getByRole('button', { name: LANGUAGES.en.search }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'No facility in the list shows' })).toContainText('cardiologist in Atlantis')
  await expect(page.getByTestId('facility-card')).toHaveCount(0)
})

test('the emergency screen shows hospitals with an estimated travel time and says the list is unchecked', async ({ page }) => {
  await page.context().setGeolocation({ latitude: 19.076, longitude: 72.8777 }) // central Mumbai
  await page.goto('/')
  await page.getByRole('button', { name: /EMERGENCY\? Get Instant Help/ }).click()
  await page.getByRole('button', { name: 'Chest Pain' }).click()
  await page.getByRole('button', { name: /Check Emergency Level/ }).click()
  const note = page.getByTestId('hospital-list-note').first()
  await expect(note).toContainText('Facility list not checked')
  await expect(page.getByText(/about \d+ min by road \(estimate\)/).first()).toBeVisible()
  // The two Mumbai hospitals the list says have an emergency room, and no invented "N mins drive".
  await expect(page.getByText('King Edward Memorial Hospital')).toBeVisible()
  await expect(page.getByText(/mins drive/)).toHaveCount(0)
})
