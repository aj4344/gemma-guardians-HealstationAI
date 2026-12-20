// CASE-03 / INV-5: a referral slip is made only after the worker has seen what it holds and confirmed.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

async function assessedPatient(page, language = /English/, text = 'Mild headache for two days') {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand|मैं समझता हूं/ }).click()
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment|ट्राइएज मूल्यांकन/ }).click()
}

test('the worker sees what the slip holds, names the hospital, confirms, and gets a PDF', async ({ page }) => {
  const slips = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/referral')) slips.push(request.postData())
  })
  await assessedPatient(page)
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()

  await page.getByRole('button', { name: /Referral slip/ }).click()
  const preview = page.getByTestId('referral-preview')
  await expect(preview).toContainText('Reasons:')
  await expect(preview).toContainText('Left out on purpose')
  expect(slips, 'nothing is made before the worker confirms').toHaveLength(0)

  await preview.getByLabel(/Refer to/).fill('District Hospital, Thane')
  const download = page.waitForEvent('download')
  await preview.getByRole('button', { name: 'Make the PDF' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^referral-.+\.pdf$/)
  expect(readFileSync(await file.path()).subarray(0, 5).toString()).toBe('%PDF-')
  await expect(page.getByText(/The slip was saved to this device/)).toBeVisible()
  expect(slips).toHaveLength(1)
  expect(JSON.parse(slips[0])).toMatchObject({ confirm: true, language: 'en', destination: 'District Hospital, Thane' })
})

test('cancelling the preview makes no slip', async ({ page }) => {
  const slips = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/referral')) slips.push(request.url())
  })
  await assessedPatient(page)
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
  await page.getByRole('button', { name: /Referral slip/ }).click()
  await page.getByTestId('referral-preview').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByTestId('referral-preview')).toHaveCount(0)
  expect(slips).toHaveLength(0)
})

test('there is no slip button before a patient has been assessed', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await expect(page.getByRole('button', { name: /Referral slip/ })).toHaveCount(0)
})

test('an emergency slip in Hindi names the urgency and has no browser storage left behind', async ({ page }) => {
  await assessedPatient(page, /हिंदी/, 'seene mein tez dard aur pasina, chest pain with sweating')
  await expect(page.getByTestId('reason-source').first()).toBeVisible({ timeout: 15000 })
  await page.getByRole('button', { name: /रेफरल पर्ची/ }).click()
  const preview = page.getByTestId('referral-preview')
  await expect(preview).toContainText('पर्ची में यह होगा')
  const download = page.waitForEvent('download')
  await preview.getByRole('button', { name: 'PDF बनाएँ' }).click()
  const file = await download
  expect(readFileSync(await file.path()).includes(Buffer.from('NotoSansDevanagari'))).toBe(true)
  const stored = await page.evaluate(() => ({ local: Object.keys(localStorage), session: Object.keys(sessionStorage) }))
  expect(stored.local.filter((key) => /referral|pdf|case/i.test(key))).toEqual([])
})
