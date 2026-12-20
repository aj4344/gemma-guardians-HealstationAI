// PRIV-06 / INV-5: a patient's data leaves the screen only after the worker has seen what it holds and confirmed.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

async function assessedPatient(page) {
  await page.goto('/')
  await page.getByRole('button', { name: /English/ }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: /I Understand/ }).click()
  await page.locator('textarea').first().fill('Mild headache for two days')
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('MEDIUM URGENCY:')).toBeVisible()
}

test('the worker sees what the file holds, confirms, and gets a watermarked file', async ({ page }) => {
  const exports = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/export')) exports.push(request.url())
  })
  await assessedPatient(page)

  await page.getByRole('button', { name: /Download this patient's data/ }).click()
  const preview = page.getByTestId('export-preview')
  await expect(preview).toContainText('Assessments: 1')
  await expect(preview).toContainText('Consent records: 1')
  expect(exports, 'nothing is exported before the worker confirms').toHaveLength(0)

  const download = page.waitForEvent('download')
  await preview.getByRole('button', { name: 'Save the file' }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^healstation-.+\.json$/)
  const bundle = JSON.parse(readFileSync(await file.path(), 'utf8'))
  expect(bundle.watermark.case).toBeTruthy()
  expect(bundle.assessments).toHaveLength(1)
  await expect(page.getByText(/Saved to this device/)).toBeVisible()
  expect(exports).toHaveLength(1)
})

test('cancelling the preview exports nothing', async ({ page }) => {
  const exports = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/export')) exports.push(request.url())
  })
  await assessedPatient(page)
  await page.getByRole('button', { name: /Download this patient's data/ }).click()
  await page.getByTestId('export-preview').getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByTestId('export-preview')).toHaveCount(0)
  expect(exports).toHaveLength(0)
})
