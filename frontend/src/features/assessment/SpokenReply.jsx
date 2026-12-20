import { useCallback, useEffect, useRef, useState } from 'react'
import { FaStop, FaVolumeUp } from 'react-icons/fa'
import { speakText } from '../../lib/speech.js'
import { ActionButton } from './styles.js'

// The reply spoken by the device's own voice (TTS-01): nothing is requested from the server and no file exists.
export function SpokenReply({ text, voice, autoPlay = false, t }) {
  const [speaking, setSpeaking] = useState(false)
  const [failed, setFailed] = useState(false)
  const stop = useRef(null)
  const started = useRef(false)

  const play = useCallback(() => {
    stop.current?.()
    setFailed(false)
    setSpeaking(true)
    stop.current = speakText(text, voice, {
      onEnd: () => setSpeaking(false),
      onError: () => {
        setSpeaking(false)
        setFailed(true)
      },
    })
  }, [text, voice])

  const halt = () => {
    stop.current?.()
    stop.current = null
    setSpeaking(false)
  }

  useEffect(() => {
    if (autoPlay && !started.current) {
      started.current = true
      play()
    }
  }, [autoPlay, play])

  useEffect(() => () => stop.current?.(), [])

  return (
    <div data-testid="spoken-reply">
      <ActionButton type="button" onClick={speaking ? halt : play} aria-pressed={speaking}>
        {speaking ? <FaStop aria-hidden="true" /> : <FaVolumeUp aria-hidden="true" />} {speaking ? t.speak_stop : t.speak_listen}
      </ActionButton>
      {failed && <p role="status">{t.speak_failed}</p>}
    </div>
  )
}
