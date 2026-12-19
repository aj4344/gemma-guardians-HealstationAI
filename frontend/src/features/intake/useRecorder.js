import { useCallback, useEffect, useRef, useState } from 'react'
import { toFailure, uploadRecording, watchJob } from '../../api/v2.js'

// Voice input (AUD-01..05). The recording goes to the server, which turns it into text and checks the text
// for danger signs. The worker then reads and, if needed, corrects the text: the assessment uses that
// confirmed text, never the raw guess. The recording itself is deleted by the server once transcribed.
export function useRecorder({ language, t, ensureCase }) {
  const [isRecording, setIsRecording] = useState(false)
  const [recordedAudio, setRecordedAudio] = useState(null)
  const [transcription, setTranscription] = useState('')
  const [isTranscribing, setIsTranscribing] = useState(false)
  const [quality, setQuality] = useState(null) // { lowConfidence, languageMismatch, detectedLanguage }
  const [confirmed, setConfirmed] = useState(true)
  const [fastPath, setFastPath] = useState(null) // the danger-sign check on the transcript (AUD-05)

  const recorder = useRef(null)
  const stream = useRef(null)
  const discard = useRef(false) // set when the visit ends mid-recording: nothing is to be transcribed
  const work = useRef(null) // AbortController for the transcription in flight
  const latest = useRef({ language, t, ensureCase })
  latest.current = { language, t, ensureCase }

  const releaseMicrophone = () => {
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = null
  }

  const transcribe = useCallback(async (audioBlob) => {
    const { language, t, ensureCase } = latest.current
    const controller = new AbortController()
    work.current = controller
    setIsTranscribing(true)
    setFastPath(null)
    try {
      const caseId = await ensureCase()
      const accepted = await uploadRecording(caseId, audioBlob, language, t.network_error, { signal: controller.signal })
      const job = await watchJob(accepted.job_id, language, { signal: controller.signal })
      if (job.status !== 'SUCCEEDED' || !job.result?.transcript) {
        throw toFailure(null, job.error?.message_localized || t.transcription_failed)
      }
      const { transcript, fast_path: danger } = job.result
      setTranscription(transcript.text)
      setQuality({
        lowConfidence: Boolean(transcript.low_confidence),
        languageMismatch: Boolean(transcript.language_mismatch),
        detectedLanguage: transcript.detected_language || null,
      })
      // Text the worker has reason to doubt must be looked at before it is used.
      setConfirmed(!transcript.low_confidence && !transcript.language_mismatch)
      setFastPath(danger || null)
    } catch (error) {
      if (controller.signal.aborted) return
      const failure = toFailure(error, t.transcription_failed)
      alert(failure.message || t.transcription_failed)
      setRecordedAudio(null)
    } finally {
      if (work.current === controller) work.current = null
      setIsTranscribing(false)
    }
  }, [])

  const startRecording = async () => {
    try {
      discard.current = false
      const media = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.current = media
      const mediaRecorder = new MediaRecorder(media)
      const chunks = []

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data)
      }
      mediaRecorder.onstop = async () => {
        releaseMicrophone()
        if (discard.current) return
        const audioBlob = new Blob(chunks, { type: mediaRecorder.mimeType || 'audio/webm' })
        setRecordedAudio(audioBlob)
        await transcribe(audioBlob)
      }

      mediaRecorder.start()
      recorder.current = mediaRecorder
      setIsRecording(true)
    } catch (error) {
      console.error('Recording failed:', error)
      const permissionMessages = {
        en: 'Could not access microphone. Please grant permission.',
        hi: 'माइक्रोफोन एक्सेस नहीं हो सका। कृपया अनुमति दें।',
        mr: 'मायक्रोफोन वापरता आला नाही. कृपया परवानगी द्या.',
      }
      alert(permissionMessages[language] || permissionMessages.en)
    }
  }

  const stopRecording = () => {
    if (recorder.current && recorder.current.state === 'recording') {
      recorder.current.stop()
      setIsRecording(false)
    }
  }

  const toggleRecording = () => {
    if (isRecording) stopRecording()
    else startRecording()
  }

  // The worker edits the text: they have read it, so it counts as confirmed.
  const editTranscription = (text) => {
    setTranscription(text)
    setConfirmed(true)
  }

  const downloadTranscription = () => {
    if (!transcription) return
    const blob = new Blob([transcription], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `transcription-${Date.now()}.txt`
    a.click()
    URL.revokeObjectURL(url)
  }

  // End of the visit: stop recording without transcribing, drop the transcript, let go of the microphone.
  const reset = useCallback(() => {
    discard.current = true
    work.current?.abort()
    if (recorder.current && recorder.current.state === 'recording') recorder.current.stop()
    recorder.current = null
    releaseMicrophone()
    setIsRecording(false)
    setIsTranscribing(false)
    setRecordedAudio(null)
    setTranscription('')
    setQuality(null)
    setConfirmed(true)
    setFastPath(null)
  }, [])

  useEffect(() => reset, [reset])

  return {
    isRecording,
    recordedAudio,
    transcription,
    isTranscribing,
    quality,
    confirmed,
    confirmTranscription: () => setConfirmed(true),
    fastPath,
    toggleRecording,
    editTranscription,
    downloadTranscription,
    reset,
  }
}
