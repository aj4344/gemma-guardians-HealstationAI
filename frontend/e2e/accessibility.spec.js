// Accessibility (FE-05): WCAG 2.1 AA checked on every screen a worker meets, in each language, with axe-core.
// A serious or critical violation fails the build. Moderate and minor findings are listed in the test output but do
// not fail it (the PRD gate is "zero serious/critical"). Touch targets are measured separately because axe's
// target-size rule is WCAG 2.2, and this product holds itself to the larger 48 px of the PRD.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const base = Number(process.env.E2E_PORT || 8021)
const HUB = `http://127.0.0.1:${base + 1}`
const PIN_DEVICE = `http://127.0.0.1:${base + 2}`
const PASSWORD = 'e2e-test-passphrase'

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
const MIN_TARGET = 48

const LANGUAGES = {
  en: {
    pick: /English/,
    accept: /I Understand/,
    go: /Get Triage Assessment/,
    high: 'Crushing chest pain with sweating for 20 minutes',
    medium: 'Mild headache for two days',
    urgency: 'HIGH URGENCY:',
  },
  hi: {
    pick: /हिंदी/,
    accept: /मैं समझता हूं/,
    go: /ट्राइएज मूल्यांकन प्राप्त करें/,
    high: 'मुझे सीने में बहुत तेज दर्द है और पसीना आ रहा है',
    medium: 'दो दिन से हल्का सिरदर्द',
    urgency: 'अत्यधिक तात्कालिकता:',
  },
  mr: {
    pick: /मराठी/,
    accept: /मला समजले/,
    go: /ट्राइएज मूल्यांकन मिळवा/,
    high: 'छातीत तीव्र दुखत आहे आणि खूप घाम येत आहे',
    medium: 'दोन दिवसांपासून सौम्य डोकेदुखी',
    urgency: 'अत्यंत तातडीचे:',
  },
}

/** The findings as text: what the rule says, and for each element its words, so that it can be found on the screen. */
async function describe(page, violations) {
  const lines = []
  for (const v of violations) {
    lines.push(`${v.impact} ${v.id}: ${v.help}`)
    for (const node of v.nodes.slice(0, 4)) {
      const words = await page
        .locator(node.target.join(' '))
        .first()
        .evaluate((el) => (el.innerText || el.getAttribute('aria-label') || el.tagName).trim().slice(0, 40))
        .catch(() => '?')
      lines.push(`    "${words}"  ${node.html.slice(0, 80)}`)
      lines.push(`      ${node.failureSummary?.split('\n').slice(1, 3).join(' | ')}`)
    }
  }
  return lines.join('\n')
}

async function audit(page, where) {
  // Colours are read where they are going, not part-way through a fade.
  await page.addStyleTag({ content: '*, *::before, *::after { transition: none !important; animation: none !important; }' })
  const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze()
  const blocking = violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  // Thrown rather than compared, so that a failure prints the findings and not axe's whole report.
  if (blocking.length) throw new Error(`${where}:\n${await describe(page, blocking)}`)
  return violations.filter((v) => !blocking.includes(v))
}

/** Buttons, links and fields that are visible but smaller than the minimum on either side, and a page wider than the screen. */
async function smallTargets(page) {
  return page.evaluate((min) => {
    const found = []
    // A page wider than the screen is shrunk by a phone to fit, which makes every word tiny.
    const root = document.documentElement
    if (root.scrollWidth > root.clientWidth + 1) found.push(`page is ${root.scrollWidth}px wide on a ${root.clientWidth}px screen`)
    const selector = 'button, a[href], input:not([type=hidden]), select, textarea, [role=button], summary'
    for (const el of document.querySelectorAll(selector)) {
      const style = getComputedStyle(el)
      if (style.visibility === 'hidden' || style.display === 'none') continue
      const box = el.getBoundingClientRect()
      if (box.width === 0 || box.height === 0) continue
      // A checkbox or radio is operated through its label: that is the target to measure. Any other field is its own target.
      const label = el.type === 'checkbox' || el.type === 'radio' ? el.labels?.[0] : null
      const rect = (label ?? el).getBoundingClientRect()
      // Links inside a sentence are exempt, as in WCAG 2.2.
      if (el.tagName === 'A' && getComputedStyle(el).display === 'inline') continue
      if (rect.width < min - 0.5 || rect.height < min - 0.5) {
        found.push(`${el.tagName.toLowerCase()}${el.type ? `[${el.type}]` : ''} "${(el.innerText || el.getAttribute('aria-label') || el.name || el.id || '').trim().slice(0, 30)}" in ${el.closest('[data-testid]')?.dataset.testid ?? 'page'} ${Math.round(rect.width)}x${Math.round(rect.height)}`)
      }
    }
    return found
  }, MIN_TARGET)
}

async function toIntake(page, language) {
  await page.goto('/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await expect(page.locator('textarea').first()).toBeVisible()
}

async function assess(page, language, text) {
  await toIntake(page, language)
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('actions')).toBeVisible()
}

test('the language screen has no serious accessibility violations', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: /English/ })).toBeVisible()
  await audit(page, 'language screen')
})

for (const [code, language] of Object.entries(LANGUAGES)) {
  test(`the notice and the intake screen are accessible in ${code}`, async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: language.pick }).click()
    await expect(page.getByTestId('disclaimer-agree')).toBeVisible()
    await audit(page, `disclaimer (${code})`)
    await page.getByTestId('disclaimer-agree').check()
    await page.getByRole('button', { name: language.accept }).click()
    await expect(page.locator('textarea').first()).toBeVisible()
    await audit(page, `intake (${code})`)
  })

  test(`a HIGH result is accessible in ${code} and is announced to a screen reader`, async ({ page }) => {
    await assess(page, language, language.high)
    await expect(page.getByText(language.urgency)).toBeVisible()
    await audit(page, `HIGH result (${code})`)
    // The urgency must reach someone who cannot see the screen without them going looking for it.
    const live = page.locator('[role="alert"], [role="status"], [aria-live]')
    await expect(live.filter({ hasText: language.urgency })).not.toHaveCount(0)
  })

  test(`a MEDIUM result is accessible in ${code}`, async ({ page }) => {
    await assess(page, language, language.medium)
    await audit(page, `MEDIUM result (${code})`)
  })
}

test.describe('the dark theme', () => {
  test('is as accessible as the light one, on the intake and the result screens', async ({ page }) => {
    const language = LANGUAGES.en
    await toIntake(page, language)
    await page.getByRole('button', { name: 'Switch to the dark theme' }).click()
    await expect(page.getByRole('button', { name: 'Switch to the light theme' })).toBeVisible()
    await audit(page, 'intake (dark)')
    await page.locator('textarea').first().fill(language.high)
    await agree(page)
    await page.getByRole('button', { name: language.go }).click()
    await expect(page.getByTestId('actions')).toBeVisible()
    await audit(page, 'HIGH result (dark)')
  })
})

test.describe('the rest of the result screen', () => {
  test.use({ geolocation: { latitude: 18.5204, longitude: 73.8567 }, permissions: ['geolocation'] })

  test('the location prompt, the facility list and the problem report are accessible', async ({ page }) => {
    const language = LANGUAGES.en
    await assess(page, language, language.high)
    await page.getByRole('button', { name: /Find Nearby Hospitals/ }).click()
    await expect(page.getByRole('button', { name: /Allow Location/ })).toBeVisible()
    await audit(page, 'location prompt')
    await page.getByRole('button', { name: /Allow Location/ }).click()
    await expect(page.getByTestId('facility-list-notice')).toBeVisible()
    await audit(page, 'facility list')

    await page.reload()
    await assess(page, language, language.high)
    await page.getByRole('button', { name: 'Report a problem with this assessment' }).click()
    await expect(page.getByTestId('problem-report')).toBeVisible()
    await audit(page, 'problem report')
  })
})

test.describe('the dialogs', () => {
  test('About and Ayushman Bharat are accessible, take the focus, and close with Escape', async ({ page }) => {
    await toIntake(page, LANGUAGES.en)
    const about = page.getByRole('button', { name: 'About' })
    await about.click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await expect(page.getByRole('dialog')).toBeFocused()
    await audit(page, 'About')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(about).toBeFocused() // the worker is back where they were

    await page.getByRole('button', { name: /Ayushman Bharat/ }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await audit(page, 'Ayushman Bharat')
    await page.getByRole('button', { name: 'Close' }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
  })
})

test.describe('PHC hub', () => {
  test.use({ baseURL: HUB })

  test('the sign-in screen is accessible, with and without an error', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: /English/ }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await audit(page, 'sign-in')
    await page.getByLabel('Username').fill('asha.sunita')
    await page.getByLabel('Password').fill('wrong-password-1')
    await page.getByRole('button', { name: /^Sign in$/ }).click()
    await expect(page.getByRole('alert')).toBeVisible()
    await audit(page, 'sign-in with an error')
  })
})

test.describe('device with a PIN', () => {
  test.use({ baseURL: PIN_DEVICE })

  test('the lock screen is accessible', async ({ page }) => {
    await page.goto('/')
    await page.getByRole('button', { name: /English/ }).click()
    await expect(page.getByRole('dialog', { name: 'App locked' })).toBeVisible()
    await audit(page, 'lock screen')
  })
})

test.describe('touch targets', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('every control a worker taps is at least 48 px on a phone', async ({ page }) => {
    const language = LANGUAGES.en
    await page.goto('/')
    const screens = {}
    screens['language'] = await smallTargets(page)
    await page.getByRole('button', { name: language.pick }).click()
    screens['notice'] = await smallTargets(page)
    await page.getByTestId('disclaimer-agree').check()
    await page.getByRole('button', { name: language.accept }).click()
    await expect(page.locator('textarea').first()).toBeVisible()
    screens['intake'] = await smallTargets(page)
    await page.locator('textarea').first().fill(language.high)
    await agree(page)
    await page.getByRole('button', { name: language.go }).click()
    await expect(page.getByTestId('actions')).toBeVisible()
    screens['result'] = await smallTargets(page)
    const small = Object.entries(screens).filter(([, found]) => found.length)
    expect(small.map(([name, found]) => `${name}:\n  ${found.join('\n  ')}`).join('\n')).toBe('')
  })
})
