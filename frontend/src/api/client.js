// The only place the app talks to the HealStation API (FE-01).
// Components and hooks call these functions; they never build URLs or read error shapes themselves.
import axios from 'axios'
import { apiUrl } from '../config'

// ── health ──────────────────────────────────────────────────────────────────────────────
export const getApiHealth = () => axios.get(apiUrl('/api'), { timeout: 10000 })

export const getSttHealth = () => axios.get(apiUrl('/api/stt-health'), { timeout: 30000 })

// ── voice ───────────────────────────────────────────────────────────────────────────────
export const transcribeRecording = (audioBlob, language) => {
  const formData = new FormData()
  formData.append('audio', new File([audioBlob], 'recording.webm', { type: 'audio/webm' }))
  formData.append('language', language)
  return axios.post(apiUrl('/api/transcribe-audio'), formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

// ── consultation ──────────────────────────────────────────────────────────────────────────
export const getDoctorResponse = (payload) =>
  axios.post(apiUrl('/api/get-doctor-response'), payload, {
    headers: { 'Content-Type': 'application/json' },
    timeout: 120000, // generation on a laptop CPU can take a while
  })

export const getAudioStatus = (filename) => axios.get(apiUrl(`/api/audio-status/${filename}`))

// ── errors ────────────────────────────────────────────────────────────────────────────────
// The server answers with a localized, patient-safe explanation in `detail` (v1) or
// `error.message_localized` (v2). Anything else is not for the user's eyes.
export const errorDetail = (error) => {
  const data = error?.response?.data
  if (typeof data?.error?.message_localized === 'string') return data.error.message_localized
  return typeof data?.detail === 'string' ? data.detail : null
}
