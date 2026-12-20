import { useEffect, useState } from 'react'
import { canSpeak, pickVoice } from '../../lib/speech.js'

// The on-device voice for the language, found ahead of time. Browsers fill their voice list late, and waiting for
// it when the worker presses "Get assessment" would delay the emergency banner, so the answer is kept up to date
// here and the submit simply uses what is known at that moment (no voice yet = the server speaks).
export function useDeviceVoice(language) {
  const [voice, setVoice] = useState(null)
  useEffect(() => {
    if (!canSpeak()) return undefined
    const synth = window.speechSynthesis
    const refresh = () => setVoice(pickVoice(synth.getVoices(), language))
    refresh()
    synth.addEventListener?.('voiceschanged', refresh)
    return () => synth.removeEventListener?.('voiceschanged', refresh)
  }, [language])
  return canSpeak() ? voice : null
}
