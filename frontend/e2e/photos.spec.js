// Photos in a visit: poor ones come with advice in the worker's language, and a photo of a lab report is read
// like a report (IMG-03, IMG-04).
import { execFileSync } from 'node:child_process'
import { expect, test } from '@playwright/test'

const python = process.env.PYTHON || 'python'
const makePhoto = (code) => execFileSync(python, ['-W', 'ignore', '-c', code], { cwd: '..', maxBuffer: 32 * 1024 * 1024 })

// Noise blurred until nothing is sharp: a photo the worker should retake.
const blurry = () =>
  makePhoto(
    `import io, sys, numpy as np; from PIL import Image, ImageFilter
a = np.random.default_rng(1).integers(60, 200, (700, 900, 3), dtype=np.uint8)
b = io.BytesIO(); Image.fromarray(a).filter(ImageFilter.GaussianBlur(14)).save(b, 'JPEG', quality=85); sys.stdout.buffer.write(b.getvalue())`,
  )

// A photographed lab report: printed lines on off-white paper, with a critical potassium.
const reportPhoto = () =>
  makePhoto(
    `import io, sys; from PIL import Image, ImageDraw, ImageFont
font = ImageFont.truetype('healstation/assets/fonts/NotoSans-Regular.ttf', 38)
page = Image.new('RGB', (1240, 1754), (238, 238, 232)); draw = ImageDraw.Draw(page)
lines = ['CITY DIAGNOSTIC LABORATORY', 'Reported on: ' + __import__('datetime').date.today().strftime('%d/%m/%Y'), 'Haemoglobin 9.5 g/dL 12.0 - 15.5',
 'Platelet count 1.8 lakh/cumm 1.5 - 4.5', 'Potassium 7.1 mmol/L 3.5 - 5.1', 'Sodium 140 mmol/L 135 - 145', 'Creatinine 1.1 mg/dL 0.6 - 1.2',
 'Random blood sugar 112 mg/dL 70 - 140', 'Urea 28 mg/dL 15 - 40', 'Serum bilirubin total 0.8 mg/dL 0.2 - 1.2', 'Comments: advised clinical correlation.']
for i, line in enumerate(lines): draw.text((90, 120 + i * 72), line, font=font, fill=(25, 25, 25))
b = io.BytesIO(); page.save(b, 'JPEG', quality=85); sys.stdout.buffer.write(b.getvalue())`,
  )

const hasTesseract = (() => {
  try {
    execFileSync('tesseract', ['--version'], { stdio: 'ignore' })
    return true
  } catch {
    return false
  }
})()

async function start(page, { language = /English/, accept = /I Understand/ } = {}) {
  await page.goto('/')
  await page.getByRole('button', { name: language }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

async function attachPhoto(page, buffer, name = 'photo.jpg') {
  await page.locator('input[type=file]').first().setInputFiles({ name, mimeType: 'image/jpeg', buffer })
  await expect(page.locator('[data-state="ready"]')).toHaveCount(1, { timeout: 60_000 })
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

test('a blurry photo is attached with advice to retake it', async ({ page }) => {
  await start(page)
  await attachPhoto(page, blurry())
  await expect(page.getByTestId('photo-advice')).toContainText('The photo looks blurry')
})

test('the advice about a poor photo is given in Hindi', async ({ page }) => {
  await start(page, { language: /हिंदी/, accept: /मैं समझता हूं/ })
  await attachPhoto(page, blurry())
  await expect(page.getByTestId('photo-advice')).toContainText('फ़ोटो धुंधली लग रही है')
})

test('a photo of a lab report with a critical potassium makes a mild complaint HIGH', async ({ page }) => {
  test.skip(!hasTesseract, 'Tesseract is not installed on this machine')
  await start(page)
  await page.locator('textarea').first().fill('Mild cough for two days')
  await attachPhoto(page, reportPhoto(), 'lab_report.jpg')
  await page.getByRole('button', { name: /Get Triage Assessment/ }).click()
  await expect(page.getByText('HIGH URGENCY:')).toBeVisible()
  await expect(page.getByText(/Potassium 7.1 mmol\/L \(report p\.1\) — critical/).first()).toBeVisible()
})
