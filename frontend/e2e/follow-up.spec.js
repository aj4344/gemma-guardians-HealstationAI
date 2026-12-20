// Follow-up visits (CASE-04): after an assessment the worker can set the day to see the patient again; ending the
// visit then clears the screen but keeps the record, which comes back on the home screen as a due follow-up where
// one tap records how it went. Without a follow-up, ending the visit erases everything as before (PRIV-03).
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const ENGLISH = { pick: /English/, accept: /I Understand/, go: /Get Triage Assessment/ }
const HINDI = { pick: /हिंदी/, accept: /मैं समझता हूं/, go: /ट्राइएज मूल्यांकन प्राप्त करें/ }

async function assess(page, language, text = 'Crushing chest pain with sweating for 20 minutes') {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('actions')).toBeVisible()
}

const followUps = async (page) => (await (await page.request.get('/api/v2/follow-ups')).json()).items

test.beforeEach(async ({ page }) => {
  // Other specs share this server: start from an empty list.
  for (const item of await followUps(page)) await page.request.delete(`/api/v2/cases/${item.case_id}`)
})

test('without a follow-up, ending the visit erases the record and offers no way to keep it', async ({ page }) => {
  await assess(page, ENGLISH)
  await expect(page.getByTestId('follow-up-setter')).toBeVisible()
  await expect(page.getByTestId('end-visit-keep')).toHaveCount(0)
  await page.getByRole('button', { name: /End visit & erase/ }).click()
  await expect(page.locator('textarea').first()).toHaveValue('')
  expect(await followUps(page)).toEqual([])
})

test('a follow-up day keeps the record after the visit ends, and the outcome closes it', async ({ page }) => {
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'In 3 days' }).click()
  await expect(page.getByTestId('follow-up-saved')).toContainText('Follow-up set for 20')

  await page.getByTestId('end-visit-keep').click()
  await expect(page.locator('textarea').first()).toHaveValue('') // the screen is clear…
  const item = page.getByTestId('follow-up-item')
  await expect(item).toHaveCount(1) // …and the record is on the due list
  await expect(item).toContainText(/Due 20\d\d-\d\d-\d\d/)
  await expect(item).toContainText('was HIGH')
  expect(await followUps(page)).toHaveLength(1)
  // Nothing about the illness is on the list.
  await expect(page.getByTestId('follow-ups')).not.toContainText(/chest|sweating/i)

  await item.getByRole('button', { name: 'Admitted' }).click()
  await expect(item).toContainText('Recorded.')
  expect(await followUps(page)).toEqual([]) // closed: it no longer waits for an outcome
  await item.getByRole('button', { name: 'Erase this record now' }).click()
  await expect(page.getByTestId('follow-ups')).toHaveCount(0)
})

test('a visit with a follow-up survives closing the page', async ({ page }) => {
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'Tomorrow' }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await page.reload()
  await expect(page.getByRole('button', { name: ENGLISH.pick })).toBeVisible()
  expect(await followUps(page)).toHaveLength(1) // pagehide did not erase it

  await page.getByRole('button', { name: ENGLISH.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: ENGLISH.accept }).click()
  await expect(page.getByTestId('follow-up-item')).toHaveCount(1)
})

test('"End visit & erase" erases even when a follow-up was set', async ({ page }) => {
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'In 7 days' }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await page.getByRole('button', { name: /End visit & erase/ }).click()
  await expect(page.locator('textarea').first()).toHaveValue('')
  expect(await followUps(page)).toEqual([])
})

test('a day outside the record\'s life is refused in the worker\'s language, and a set day can be removed', async ({ page }) => {
  await assess(page, HINDI, 'मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है')
  await expect(page.getByTestId('follow-up-setter')).toContainText('फ़ॉलो-अप विज़िट')
  await page.locator('#follow-up-day').fill('2020-01-01')
  await page.getByRole('button', { name: 'दिन तय करें' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'फ़ॉलो-अप' })).toBeVisible()
  await expect(page.getByTestId('follow-up-saved')).toHaveCount(0)

  // exact: Playwright matches names by substring, and "आकलन" (assessment) contains "कल" (tomorrow)
  await page.getByRole('button', { name: 'कल', exact: true }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await expect(page.getByTestId('end-visit-keep')).toBeVisible()
  await page.getByRole('button', { name: 'फ़ॉलो-अप हटाएं' }).click()
  await expect(page.getByTestId('follow-up-saved')).toHaveCount(0)
  await expect(page.getByTestId('end-visit-keep')).toHaveCount(0)
})

test('follow-ups leave nothing in browser storage', async ({ page }) => {
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'Tomorrow' }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await page.getByTestId('end-visit-keep').click()
  await expect(page.getByTestId('follow-up-item')).toHaveCount(1)
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))
  expect(stored.toLowerCase()).not.toMatch(/follow|outcome|pseudonym|chest/)
})

test('a visit left alone for 15 minutes is cleared, and kept only when a follow-up was set', async ({ page }) => {
  await page.clock.install()
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'In 3 days' }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await page.clock.fastForward('15:30')
  await expect(page.getByText(/screen was cleared after 15 minutes.*record was kept/)).toBeVisible()
  await expect(page.locator('textarea').first()).toHaveValue('')
  await expect(page.getByTestId('follow-up-item')).toHaveCount(1)
  expect(await followUps(page)).toHaveLength(1)
})

test('"Start new consultation" with a follow-up set keeps the record, and without one erases it', async ({ page }) => {
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: 'Tomorrow' }).click()
  await expect(page.getByTestId('follow-up-saved')).toBeVisible()
  await page.getByRole('button', { name: /Start New Consultation/ }).click()
  await expect(page.getByTestId('follow-up-item')).toHaveCount(1)

  for (const item of await followUps(page)) await page.request.delete(`/api/v2/cases/${item.case_id}`)
  await assess(page, ENGLISH)
  await page.getByRole('button', { name: /Start New Consultation/ }).click()
  await expect(page.locator('textarea').first()).toHaveValue('')
  expect(await followUps(page)).toEqual([])
})
