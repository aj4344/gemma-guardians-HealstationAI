// Speaking the reply with the device's own voice (TTS-01).
//
// A browser voice is used only if it runs ON the device (`localService`). Some browsers ship "network" voices that
// send the text to a remote service to be spoken; the reply contains health information, so those are never used
// (INV-5). With no local voice for the language the server makes the audio instead (offline, sealed, TTS-02).

// Browsers report languages as "hi-IN", "hi_IN" or, on some Android builds, "hin-IND".
const PRIMARY = { eng: 'en', hin: 'hi', mar: 'mr' }
// Within a language, the Indian voice first.
const PREFERRED = { en: ['en-in', 'en-gb', 'en-us'], hi: ['hi-in'], mr: ['mr-in'] }

const normalize = (lang) => String(lang || '').toLowerCase().replace(/_/g, '-')

export const primaryLanguage = (lang) => {
  const first = normalize(lang).split('-')[0]
  return PRIMARY[first] || first
}

// The best on-device voice for en | hi | mr, or null. `voices` is what speechSynthesis.getVoices() returns.
export function pickVoice(voices, language) {
  const local = (voices || []).filter(
    (voice) => voice && voice.localService === true && primaryLanguage(voice.lang) === language,
  )
  if (local.length === 0) return null
  const order = PREFERRED[language] || []
  const rank = (voice) => {
    const place = order.indexOf(normalize(voice.lang))
    return (place === -1 ? order.length : place) * 2 + (voice.default ? 0 : 1)
  }
  return [...local].sort((a, b) => rank(a) - rank(b))[0]
}

// Long utterances stop part-way in some browsers, so the reply is spoken a sentence or two at a time.
export function splitForSpeech(text, max = 180) {
  const sentences = String(text || '').replace(/\s+/g, ' ').trim().match(/[^.!?।॥]+[.!?।॥]*/g) || []
  const chunks = []
  let current = ''
  for (const raw of sentences) {
    const sentence = raw.trim()
    if (!sentence) continue
    const joined = current ? `${current} ${sentence}` : sentence
    if (joined.length <= max) {
      current = joined
      continue
    }
    if (current) chunks.push(current)
    current = ''
    let rest = sentence
    while (rest.length > max) {
      let cut = rest.lastIndexOf(' ', max)
      if (cut < max / 2) cut = max
      chunks.push(rest.slice(0, cut).trim())
      rest = rest.slice(cut).trim()
    }
    current = rest
  }
  if (current) chunks.push(current)
  return chunks
}

export const canSpeak = () =>
  typeof window !== 'undefined' && 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance === 'function'

// Starts speaking; returns a function that stops it. `onEnd` runs after the last sentence, `onError` if the engine fails.
export function speakText(text, voice, { onEnd, onError } = {}) {
  const synth = window.speechSynthesis
  synth.cancel()
  const chunks = splitForSpeech(text)
  let stopped = false
  if (chunks.length === 0) {
    onEnd?.()
    return () => {}
  }
  chunks.forEach((chunk, index) => {
    const utterance = new window.SpeechSynthesisUtterance(chunk)
    utterance.voice = voice
    utterance.lang = voice.lang
    if (index === chunks.length - 1) utterance.onend = () => !stopped && onEnd?.()
    utterance.onerror = (event) => {
      // Stopping the reply ourselves also raises these.
      if (stopped || event?.error === 'interrupted' || event?.error === 'canceled') return
      stopped = true
      synth.cancel()
      onError?.(event?.error)
    }
    synth.speak(utterance)
  })
  return () => {
    stopped = true
    synth.cancel()
  }
}
