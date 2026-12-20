// A lab report in a visit: the worker uploads a PDF, and a critical value in it raises the result (PDF-04, FUS-03).
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

async function startConsultation(page, { language = /English/, accept = /I Understand/ } = {}) {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

// A one-page PDF with a text layer, one line per row.
function pdf(lines) {
  const esc = (line) => line.replace(/[\\()]/g, (c) => `\\${c}`)
  const content = `BT /F1 10 Tf 14 TL 40 760 Td\n${lines.map((l) => `(${esc(l)}) Tj T*`).join('\n')}\nET`
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ]
  let out = '%PDF-1.4\n'
  const offsets = []
  objects.forEach((body, i) => {
    offsets.push(out.length)
    out += `${i + 1} 0 obj\n${body}\nendobj\n`
  })
  const xref = out.length
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`
  offsets.forEach((o) => (out += `${String(o).padStart(10, '0')} 00000 n \n`))
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`
  return Buffer.from(out, 'latin1')
}

const today = () => {
  const d = new Date()
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()}`
}

async function attach(page, name, buffer) {
  await page.locator('input[type=file]').first().setInputFiles({ name, mimeType: 'application/pdf', buffer })
  await expect(page.locator('[data-state="ready"]')).toHaveCount(1, { timeout: 30_000 })
}

test.beforeEach(async ({ page }) => {
  page.consoleErrors = []
  page.on('console', (message) => {
    if (message.type() === 'error' && !/Failed to load resource/.test(message.text())) page.consoleErrors.push(message.text())
  })
  page.on('pageerror', (error) => page.consoleErrors.push(`pageerror: ${error.message}`))
})

test.afterEach(async ({ page }) => {
  expect(page.consoleErrors, 'the browser console must stay clean').toEqual([])
})

test('a critical potassium in an uploaded report makes a mild complaint HIGH and cites the page', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild cough for two days')
  await attach(page, 'lab.pdf', pdf([`Reported on: ${today()}`, 'Potassium 7.1 mmol/L 3.5 - 5.1', 'Sodium 140 mmol/L 135 - 145']))

  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  const reason = page.getByText(/Potassium 7.1 mmol\/L \(report p\.1\) — critical/).first()
  await expect(reason).toBeVisible()
  // The reason says where it came from (FUS-03), in a chip beside it.
  await expect(page.getByTestId('reason-source').filter({ hasText: 'report p.1' }).first()).toBeVisible()
  // CASE-02: the values read from the report are in a table, the critical one first and highlighted.
  const rows = page.getByTestId('lab-table').locator('tbody tr')
  await expect(rows.first()).toHaveAttribute('data-flag', 'critical')
  await expect(rows.first()).toContainText('Potassium')
  await expect(rows.first()).toContainText('7.1 mmol/L')
  await expect(rows.nth(1)).toHaveAttribute('data-flag', 'normal')
})

test('a normal report changes nothing and a mild complaint is still not called low', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild cough for two days')
  await attach(page, 'lab.pdf', pdf([`Reported on: ${today()}`, 'Potassium 4.1 mmol/L 3.5 - 5.1']))
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()

  await expect(page.getByTestId('lab-table').locator('tr[data-flag="critical"]')).toHaveCount(0)
  await expect(page.getByTestId('lab-table').locator('tr[data-flag="normal"]')).toHaveCount(1)
  await expect(page.getByText('LOW URGENCY:')).toHaveCount(0)
  await expect(page.getByText(/URGENCY:/).first()).toBeVisible()
})

test('the same critical value is reported in Hindi with a Hindi source chip', async ({ page }) => {
  await startConsultation(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
  await page.locator('textarea').first().fill('हल्की खांसी दो दिन से')
  await attach(page, 'lab.pdf', pdf([`Reported on: ${today()}`, 'Potassium 7.1 mmol/L 3.5 - 5.1']))
  await page.getByRole('button', { name: /ट्राइएज मूल्यांकन प्राप्त करें/ }).click()

  await expect(page.getByText(/पोटैशियम 7\.1 mmol\/L \(रिपोर्ट पृ\.1\) — गंभीर/).first()).toBeVisible()
  await expect(page.getByTestId('reason-source').filter({ hasText: 'रिपोर्ट पृ.1' }).first()).toBeVisible()
})

test('a value the report gives no range for is not called normal', async ({ page }) => {
  await startConsultation(page)
  await page.locator('textarea').first().fill('Mild cough for two days')
  await attach(page, 'lab.pdf', pdf([`Reported on: ${today()}`, 'Sodium 140 mmol/L']))
  await agree(page)
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  const row = page.getByTestId('lab-table').locator('tbody tr').first()
  await expect(row).toHaveAttribute('data-flag', 'unknown')
  await expect(row).toContainText('No range given')
  await expect(row).not.toContainText('Normal')
})
