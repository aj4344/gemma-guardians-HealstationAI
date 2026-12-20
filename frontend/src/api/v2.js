// HealStation API v2: cases, streaming uploads, assessments and jobs (FE-03).
//
// Rules this module keeps for the rest of the app:
//  * every state-changing request carries an Idempotency-Key, so a retry over flaky Wi-Fi never duplicates;
//  * every request names the app language (Accept-Language), so server messages arrive already localized;
//  * errors are turned into one shape, `ApiFailure`, whose `message` is safe to show to the worker.
import axios from 'axios'
import { apiUrl } from '../config'
import { authedFetch } from './session.js'

const V2 = '/api/v2'

const randomKey = () =>
  globalThis.crypto?.randomUUID?.() ??
  `k${Date.now().toString(36)}${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`

const headersFor = (language, extra = {}) => ({ 'Accept-Language': language || 'en', ...extra })

// ── errors ──────────────────────────────────────────────────────────────────────────────
export class ApiFailure extends Error {
  constructor({ code, message, retryable = false, retryAfter = null, status = null, data = null }) {
    super(message)
    this.name = 'ApiFailure'
    this.code = code
    this.retryable = retryable
    this.retryAfter = retryAfter
    this.status = status
    this.data = data
  }
}

// Turns whatever went wrong into an ApiFailure. `fallback` is the localized text for "we could not even
// reach the server", which only the caller can provide in the right language.
export const toFailure = (error, fallback) => {
  if (error instanceof ApiFailure) return error
  if (axios.isCancel?.(error) || error?.name === 'AbortError') {
    return new ApiFailure({ code: 'CANCELLED', message: '', retryable: false })
  }
  const body = error?.response?.data
  const envelope = body?.error
  if (envelope?.code) {
    return new ApiFailure({
      code: envelope.code,
      message: envelope.message_localized || fallback,
      retryable: Boolean(envelope.retryable),
      retryAfter: envelope.retry_after_s ?? null,
      status: error.response.status,
      data: body,
    })
  }
  return new ApiFailure({ code: 'NETWORK_ERROR', message: fallback, retryable: true })
}

// ── health ──────────────────────────────────────────────────────────────────────────────
export const getReadiness = async () => {
  // 503 means "unavailable" but still carries a body; axios throws on it, so accept every status.
  const response = await axios.get(apiUrl(`${V2}/health/ready`), { timeout: 10000, validateStatus: () => true })
  return response.data
}

// ── cases ───────────────────────────────────────────────────────────────────────────────
export const createCase = async (language, fallback) => {
  try {
    const { data } = await axios.post(
      apiUrl(`${V2}/cases`),
      { language },
      { headers: headersFor(language, { 'Idempotency-Key': randomKey() }), timeout: 20000 },
    )
    return data.case_id
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// Ends the visit on the server: the case and everything attached to it are erased (crypto-shred).
// `keepalive` lets the request finish while the page is closing; failures are not worth reporting.
export const eraseCase = (caseId, { keepalive = false } = {}) =>
  authedFetch(apiUrl(`${V2}/cases/${caseId}`), { method: 'DELETE', keepalive }).then(
    (response) => response.ok || response.status === 404,
    () => false,
  )

// ── consent (PRIV-05) ───────────────────────────────────────────────────────────────────
// The notice to read to the patient, in their language. `reviewed` is false until counsel has approved it.
export const getNotice = async (language, fallback) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/consent/notice`), {
      params: { language },
      headers: headersFor(language),
      timeout: 10000,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

export const recordConsent = async (caseId, { noticeVersion, language }, fallback) => {
  try {
    await axios.post(
      apiUrl(`${V2}/cases/${caseId}/consent`),
      { method: 'verbal_recorded', notice_version: noticeVersion, language },
      { headers: headersFor(language, { 'Idempotency-Key': randomKey() }), timeout: 15000 },
    )
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// ── export of the patient's own data (PRIV-06, PRIV-08) ─────────────────────────────────────────────
// Counts of what the file would hold; no content.
export const previewExport = async (caseId, language, fallback) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/export/preview`), {
      headers: headersFor(language),
      timeout: 15000,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// The file itself, after the person has seen the preview and confirmed.
export const downloadExport = async (caseId, language, fallback) => {
  let response
  try {
    response = await authedFetch(apiUrl(`${V2}/cases/${caseId}/export`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headersFor(language) },
      body: JSON.stringify({ confirm: true }),
    })
  } catch {
    throw toFailure(null, fallback)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw toFailure({ response: { data: body, status: response.status } }, fallback)
  }
  const filename = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'healstation-case.json'
  return { blob: await response.blob(), filename }
}

// ── referral slip (CASE-03) ─────────────────────────────────────────────────────────────────────
// Counts of what the slip would hold; no content. Nothing leaves the device by itself (INV-5).
export const previewReferral = async (caseId, language, fallback) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/referral/preview`), {
      headers: headersFor(language),
      params: { language },
      timeout: 15000,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// The PDF, after the person has seen the preview and confirmed. ``destination`` is the facility, typed by them.
export const downloadReferral = async (caseId, language, destination, fallback) => {
  let response
  try {
    response = await authedFetch(apiUrl(`${V2}/cases/${caseId}/referral`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headersFor(language) },
      body: JSON.stringify({ confirm: true, language, destination: destination.trim() || null }),
    })
  } catch {
    throw toFailure(null, fallback)
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw toFailure({ response: { data: body, status: response.status } }, fallback)
  }
  const filename = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '')?.[1] || 'referral.pdf'
  return { blob: await response.blob(), filename }
}

// ── attachments ─────────────────────────────────────────────────────────────────────────
export const uploadAttachment = async (caseId, file, language, fallback, { onProgress, signal } = {}) => {
  const form = new FormData()
  form.append('file', file, file.name)
  try {
    const { data } = await axios.post(apiUrl(`${V2}/cases/${caseId}/attachments`), form, {
      headers: headersFor(language, { 'Idempotency-Key': randomKey() }),
      timeout: 0, // large scans on a slow link; the user can cancel
      signal,
      onUploadProgress: (event) => {
        if (onProgress && event.total) onProgress(event.loaded / event.total)
      },
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

export const getAttachment = async (caseId, attachmentId, language, fallback, { signal } = {}) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/attachments/${attachmentId}`), {
      headers: headersFor(language),
      timeout: 15000,
      signal,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// What was read from one PDF report (values, units, ranges, flags, sources). Best effort: callers show what they get.
export const getLabs = async (caseId, attachmentId, language, { signal } = {}) => {
  const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/attachments/${attachmentId}/labs`), {
    headers: headersFor(language),
    timeout: 15000,
    signal,
  })
  return data
}

// De-identified scans of the visit (IMGX-06): the series with their slices and the windows each one offers.
export const listImaging = async (caseId, language, { signal } = {}) => {
  const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/imaging`), {
    headers: headersFor(language),
    timeout: 15000,
    signal,
  })
  return data
}

// What the AI said about the visit's pictures (IMGX-08): always answers, with `enabled: false` while the assist is off.
export const getAssist = async (caseId, language, { signal } = {}) => {
  const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/assist`), {
    headers: headersFor(language),
    timeout: 15000,
    signal,
  })
  return data
}

// Pictures and the export are plain GETs the browser can use directly (an <img> source, a download link).
export const sliceUrl = (caseId, seriesId, n, preset) =>
  apiUrl(`${V2}/cases/${caseId}/imaging/${seriesId}/slices/${n}${preset ? `?window=${encodeURIComponent(preset)}` : ''}`)
export const exportUrl = (caseId, seriesId) => apiUrl(`${V2}/cases/${caseId}/imaging/${seriesId}/export`)

export const deleteAttachment = (caseId, attachmentId) =>
  axios.delete(apiUrl(`${V2}/cases/${caseId}/attachments/${attachmentId}`), { timeout: 15000 }).then(
    () => true,
    (error) => error?.response?.status === 404,
  )

// ── voice ───────────────────────────────────────────────────────────────────────────────
const AUDIO_EXTENSIONS = { 'audio/webm': 'webm', 'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'audio/mpeg': 'mp3', 'audio/wav': 'wav' }

export const uploadRecording = async (caseId, blob, language, fallback, { signal } = {}) => {
  const mime = (blob.type || 'audio/webm').split(';')[0]
  const form = new FormData()
  form.append('language', language) // the server reads this field before the recording
  form.append('audio', new File([blob], `recording.${AUDIO_EXTENSIONS[mime] || 'webm'}`, { type: mime }))
  try {
    const { data } = await axios.post(apiUrl(`${V2}/cases/${caseId}/transcriptions`), form, {
      headers: headersFor(language, { 'Idempotency-Key': randomKey() }),
      timeout: 60000,
      signal,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// ── assessment ──────────────────────────────────────────────────────────────────────────
// Resolves with { fastPath, jobId, assessmentId }. When the queue is full the server still answers with the
// fast-path result (the safety rules never wait for the queue); that comes back as `queueFull` so the
// caller can show it at once and offer a retry.
export const startAssessment = async (caseId, { symptoms, vitals, language, sources, speech }, fallback) => {
  try {
    const { data } = await axios.post(
      apiUrl(`${V2}/cases/${caseId}/assess`),
      {
        symptoms_confirmed: symptoms,
        vitals: vitals || undefined,
        language,
        symptom_sources: sources?.length ? sources : undefined,
        // 'none' = this device speaks the reply itself (TTS-01); the server then makes no audio.
        speech: speech || undefined,
      },
      { headers: headersFor(language, { 'Idempotency-Key': randomKey() }), timeout: 30000 },
    )
    return {
      fastPath: data.fast_path,
      jobId: data.job_id,
      assessmentId: data.assessment_id,
      pendingReports: data.pending_reports || 0,
      consent: data.consent,
      queueFull: null,
      consentRequired: null,
    }
  } catch (error) {
    const failure = toFailure(error, fallback)
    // Both refusals still carry what the safety rules found: the worker sees it at once.
    if ((failure.code === 'QUEUE_FULL' || failure.code === 'CONSENT_REQUIRED') && failure.data?.fast_path) {
      return {
        fastPath: failure.data.fast_path,
        jobId: null,
        assessmentId: failure.data.assessment_id,
        pendingReports: failure.data.pending_reports || 0,
        consent: failure.data.consent,
        queueFull: failure.code === 'QUEUE_FULL' ? failure : null,
        consentRequired: failure.code === 'CONSENT_REQUIRED' ? failure : null,
      }
    }
    throw failure
  }
}

// ── jobs ────────────────────────────────────────────────────────────────────────────────
const TERMINAL = new Set(['SUCCEEDED', 'FAILED', 'TIMED_OUT', 'CANCELLED'])

export const getJob = async (jobId, language, { signal } = {}) => {
  const { data } = await axios.get(apiUrl(`${V2}/jobs/${jobId}`), { headers: headersFor(language), timeout: 15000, signal })
  return data
}

// Reads a text/event-stream response and calls onEvent(name, data) for each event.
const readEvents = async (response, onEvent) => {
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) return
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
    let boundary
    while ((boundary = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      let name = 'message'
      const data = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) name = line.slice(6).trim()
        else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
      }
      if (data.length) onEvent(name, JSON.parse(data.join('\n')))
    }
  }
}

const sleep = (ms, signal) =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => { clearTimeout(timer); resolve() }, { once: true })
  })

// Follows one job to its end and resolves with the final job view (status, result, localized error).
// Progress events (`stage`, `progress`) go to onProgress so the UI can name what is happening. Server-Sent
// Events are used when the browser allows streaming; otherwise (or if the stream breaks) the job is polled.
export const watchJob = async (jobId, language, { onProgress, signal } = {}) => {
  try {
    let final = null
    const response = await authedFetch(apiUrl(`${V2}/jobs/${jobId}/events`), {
      headers: headersFor(language, { Accept: 'text/event-stream' }),
      signal,
    })
    if (response.ok && response.body) {
      await readEvents(response, (name, data) => {
        if (name === 'progress') onProgress?.(data)
        else if (name === 'done') final = data
      })
    }
    if (final) return final
  } catch (error) {
    if (signal?.aborted) throw error
    // fall through to polling
  }
  for (;;) {
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError')
    const job = await getJob(jobId, language, { signal })
    if (TERMINAL.has(job.status)) return job
    onProgress?.(job)
    await sleep(1000, signal)
  }
}

// ── first aid while waiting (CASE-05) ───────────────────────────────────────────────────────────
// The whole static library: fixed text, nothing about any patient. Kept in memory for the page's life only.
const firstAidLibraries = new Map()

export const getFirstAidLibrary = async (language, fallback) => {
  const key = language || 'en'
  if (firstAidLibraries.has(key)) return firstAidLibraries.get(key)
  try {
    const { data } = await axios.get(apiUrl(`${V2}/first-aid`), {
      headers: headersFor(key),
      params: { language: key },
      timeout: 15000,
    })
    firstAidLibraries.set(key, data)
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// Which guides the case's latest assessment calls for: ids only, and only after a HIGH result.
export const getFirstAidForCase = async (caseId, language, fallback) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/cases/${caseId}/first-aid`), {
      headers: headersFor(language),
      timeout: 15000,
    })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// ── follow-ups and outcomes (CASE-04) ───────────────────────────────────────────────────────────
// `day` is a YYYY-MM-DD string, or null to remove the follow-up. The server keeps it inside the record's life.
export const setFollowUp = async (caseId, day, language, fallback) => {
  try {
    const { data } = await axios.put(
      apiUrl(`${V2}/cases/${caseId}/follow-up`),
      { follow_up_on: day },
      { headers: headersFor(language), timeout: 15000 },
    )
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

export const recordOutcome = async (caseId, outcome, language, fallback) => {
  try {
    const { data } = await axios.put(
      apiUrl(`${V2}/cases/${caseId}/outcome`),
      { outcome },
      { headers: headersFor(language), timeout: 15000 },
    )
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// The caller's follow-ups still waiting for an outcome, overdue first.
export const listFollowUps = async (language, fallback) => {
  try {
    const { data } = await axios.get(apiUrl(`${V2}/follow-ups`), { headers: headersFor(language), timeout: 15000 })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

// ── report a problem with an assessment (QA-04) ─────────────────────────────────────────────────────
// The preview returns the symptom text as it would be kept (identifiers removed) so the worker can take names out
// before sending. Nothing is stored until `sendProblemReport`.
export const previewProblemReport = async (caseId, assessmentId, { symptoms, note }, language, fallback) => {
  try {
    const { data } = await axios.post(
      apiUrl(`${V2}/cases/${caseId}/assessments/${assessmentId}/problem-report/preview`),
      { symptoms, note: note || null },
      { headers: headersFor(language), timeout: 15000 },
    )
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

export const sendProblemReport = async (caseId, assessmentId, { category, symptoms, note }, language, fallback) => {
  try {
    const { data } = await axios.post(
      apiUrl(`${V2}/cases/${caseId}/assessments/${assessmentId}/problem-report`),
      { category, symptoms, note: note || null },
      { headers: headersFor(language, { 'Idempotency-Key': randomKey() }), timeout: 15000 },
    )
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}
