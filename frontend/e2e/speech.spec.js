// TTS-01: the reply is spoken by the device's own voice when it has one for the language; otherwise by the server's
// offline voice, kept sealed under the case (TTS-02). A "network" voice (one that sends the text to a remote service)
// is never used: the reply contains health information.
import { expect, test } from '@playwright/test'
import { agree } from './support.js'

const PORT = Number(process.env.E2E_PORT || 8021)
const WITH_SERVER_VOICE = `http://127.0.0.1:${PORT + 3}`

const HINDI = { pick: /हिंदी/, accept: /मैं समझता हूं/, go: /ट्राइएज मूल्यांकन प्राप्त करें/, listen: 'उत्तर सुनें', stop: 'रोकें' }
const ENGLISH = { pick: /English/, accept: /I Understand/, go: /Get Triage Assessment/, listen: 'Listen to the reply', stop: 'Stop' }
const HINDI_TEXT = 'दो दिन से हल्का सिरदर्द है'
const ENGLISH_TEXT = 'Mild headache for two days'

const voice = (name, lang, localService = true) => ({ name, lang, localService, default: true })

// A speechSynthesis that records what it is asked to say (a real one needs a sound device and installed voices).
const fakeSpeech = (voices) => `(() => {
  const voices = ${JSON.stringify(voices)}
  const spoken = []
  class Utterance { constructor(text) { this.text = text; this.lang = ''; this.voice = null } }
  window.SpeechSynthesisUtterance = Utterance
  window.__spoken = spoken
  Object.defineProperty(window, 'speechSynthesis', {
    configurable: true,
    value: {
      getVoices: () => voices,
      speak: (u) => {
        spoken.push({ text: u.text, lang: u.lang, voice: u.voice && u.voice.name })
        setTimeout(() => u.onend && u.onend({}), 10)
      },
      cancel: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
    },
  })
})()`

async function assess(page, language, text, voices, baseURL) {
  const requests = { assess: null, speech: [], legacyAudio: [] }
  page.on('request', (request) => {
    const url = request.url()
    if (request.method() === 'POST' && /\/api\/v2\/cases\/[0-9a-f]{32}\/assess$/.test(url)) requests.assess = request.postDataJSON()
    if (/\/assessments\/[0-9a-f]{32}\/speech(\?|$)/.test(url)) requests.speech.push(url)
    if (url.includes('/api/audio')) requests.legacyAudio.push(url)
  })
  if (voices) await page.addInitScript(fakeSpeech(voices))
  await page.goto(baseURL ? `${baseURL}/` : '/')
  await page.getByRole('button', { name: language.pick }).click()
  await page.getByTestId('disclaimer-agree').check()
  await page.getByRole('button', { name: language.accept }).click()
  await page.locator('textarea').first().fill(text)
  await agree(page)
  await page.getByRole('button', { name: language.go }).click()
  await expect(page.getByTestId('problem-report')).toBeVisible()
  return requests
}

const spoken = (page) => page.evaluate(() => window.__spoken)

test.describe('a voice on the device', () => {
  test('speaks the reply in the worker\'s language and asks the server for no audio', async ({ page }) => {
    const requests = await assess(page, HINDI, HINDI_TEXT, [voice('Hindi (device)', 'hi-IN')])
    expect(requests.assess.speech).toBe('none')

    await expect.poll(async () => (await spoken(page)).length).toBeGreaterThan(0)
    const first = (await spoken(page))[0]
    expect(first.lang).toBe('hi-IN')
    expect(first.voice).toBe('Hindi (device)')
    expect(requests.speech).toEqual([]) // no server audio was fetched…
    expect(requests.legacyAudio).toEqual([]) // …and none of the old plain files either
    await expect(page.locator('audio')).toHaveCount(0)
  })

  test('can be played again from the result', async ({ page }) => {
    await assess(page, ENGLISH, ENGLISH_TEXT, [voice('English (device)', 'en-IN')])
    await expect.poll(async () => (await spoken(page)).length).toBeGreaterThan(0)
    const before = (await spoken(page)).length
    const listen = page.getByRole('button', { name: ENGLISH.listen })
    await listen.click()
    await expect.poll(async () => (await spoken(page)).length).toBeGreaterThan(before)
  })

  test('a Hindi screen does not use an English voice: the server speaks', async ({ page }) => {
    const requests = await assess(page, HINDI, HINDI_TEXT, [voice('English (device)', 'en-US')], WITH_SERVER_VOICE)
    expect(requests.assess.speech).toBe('server')
    await expect.poll(() => requests.speech.length).toBeGreaterThan(0)
    expect(await spoken(page)).toEqual([])
  })

  test('a "network" voice is never used: it would send the reply to a remote service', async ({ page }) => {
    const requests = await assess(page, ENGLISH, ENGLISH_TEXT, [voice('Cloud English', 'en-IN', false)], WITH_SERVER_VOICE)
    expect(requests.assess.speech).toBe('server')
    expect(await spoken(page)).toEqual([])
  })
})

test.describe('no voice on the device', () => {
  test('the server\'s offline voice is fetched through the case, sealed, and plays', async ({ page }) => {
    const responses = []
    page.on('response', (response) => {
      if (/\/speech(\?|$)/.test(response.url())) responses.push(response)
    })
    const requests = await assess(page, ENGLISH, ENGLISH_TEXT, [], WITH_SERVER_VOICE)
    expect(requests.assess.speech).toBe('server')

    await expect(page.locator('audio')).toHaveCount(1)
    await expect.poll(() => responses.length).toBeGreaterThan(0)
    expect([200, 206]).toContain(responses[0].status()) // a browser asks for the audio in ranges (so it can seek)
    const headers = responses[0].headers()
    expect(headers['content-type']).toBe('audio/wav')
    expect(headers['cache-control']).toBe('no-store')
    expect(requests.legacyAudio).toEqual([])
    // The spoken reply is not kept in the browser either.
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
  })

  test('a browser with no speech support still gets the server voice', async ({ page }) => {
    const requests = await assess(page, ENGLISH, ENGLISH_TEXT, null, WITH_SERVER_VOICE)
    await expect(page.locator('audio')).toHaveCount(1)
    expect(requests.assess.speech).toBe('server')
  })

  test('with the server voice switched off there is simply no audio, and the text stands', async ({ page }) => {
    const requests = await assess(page, ENGLISH, ENGLISH_TEXT, [])
    expect(requests.assess.speech).toBe('server')
    await expect(page.locator('audio')).toHaveCount(0)
    await expect(page.getByTestId('spoken-reply')).toHaveCount(0)
  })
})
