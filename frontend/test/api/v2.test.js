import axios from 'axios'
import { describe, expect, it, vi } from 'vitest'
import * as api from '../../src/api/v2.js'
import { bodyOf, envelope, stubAxios } from '../http.js'

const http = stubAxios()
const FALLBACK = 'Could not reach the server'
const CASE = 'c'.repeat(32)

describe('errors', () => {
  it('turns the server envelope into a failure with the localized message', async () => {
    http.answer(() => envelope(429, 'QUEUE_FULL', 'व्यस्त है', { retryable: true, retry_after_s: 12 }))
    const failure = await api.createCase('hi', FALLBACK).catch((e) => e)
    expect(failure).toBeInstanceOf(api.ApiFailure)
    expect(failure).toMatchObject({ code: 'QUEUE_FULL', message: 'व्यस्त है', retryable: true, retryAfter: 12, status: 429 })
  })

  it('falls back to the caller\'s text when the server gave none, or could not be reached', async () => {
    http.answer(() => envelope(500, 'INTERNAL_ERROR', ''))
    expect((await api.createCase('en', FALLBACK).catch((e) => e)).message).toBe(FALLBACK)
    http.answer(() => {
      throw new Error('socket hang up')
    })
    expect(await api.createCase('en', FALLBACK).catch((e) => e)).toMatchObject({ code: 'NETWORK_ERROR', retryable: true, message: FALLBACK })
  })

  it('recognises a cancelled request, and leaves a failure as it is', () => {
    expect(api.toFailure(new DOMException('x', 'AbortError'), FALLBACK).code).toBe('CANCELLED')
    expect(api.toFailure(new axios.CanceledError('x'), FALLBACK).code).toBe('CANCELLED')
    const failure = new api.ApiFailure({ code: 'X', message: 'm' })
    expect(api.toFailure(failure, FALLBACK)).toBe(failure)
    expect(api.toFailure(null, FALLBACK).code).toBe('NETWORK_ERROR')
  })
})

describe('requests that change something', () => {
  it('send a fresh idempotency key and name the language', async () => {
    http.answer(() => ({ status: 201, data: { case_id: CASE } }))
    expect(await api.createCase('mr', FALLBACK)).toBe(CASE)
    await api.createCase('mr', FALLBACK)
    const [first, second] = http.calls
    expect(first.headers['Accept-Language']).toBe('mr')
    expect(first.headers['Idempotency-Key']).toBeTruthy()
    expect(first.headers['Idempotency-Key']).not.toBe(second.headers['Idempotency-Key'])
    expect(bodyOf(first)).toEqual({ language: 'mr' })
  })

  it('record consent with the notice version the worker read', async () => {
    await api.recordConsent(CASE, { noticeVersion: 'v1', language: 'hi' }, FALLBACK)
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/consent`)
    expect(bodyOf(http.last())).toEqual({ method: 'verbal_recorded', notice_version: 'v1', language: 'hi' })
    http.answer(() => envelope(409, 'NOTICE_OUTDATED', 'पुरानी सूचना'))
    await expect(api.recordConsent(CASE, { noticeVersion: 'v0', language: 'hi' }, FALLBACK)).rejects.toMatchObject({ code: 'NOTICE_OUTDATED' })
  })

  it('fetch the notice in the language asked', async () => {
    http.answer(() => ({ data: { version: 'v1', text: 'notice' } }))
    expect((await api.getNotice('hi', FALLBACK)).version).toBe('v1')
    expect(http.last().params).toEqual({ language: 'hi' })
  })
})

describe('startAssessment', () => {
  const asked = { symptoms: 'chest pain', language: 'en', sources: ['typed'] }

  it('returns what the safety rules found and the job to follow', async () => {
    http.answer(() => ({
      data: { fast_path: { urgency: 'high' }, job_id: 'j1', assessment_id: 'a1', pending_reports: 2, consent: 'verbal_recorded' },
    }))
    const started = await api.startAssessment(CASE, asked, FALLBACK)
    expect(started).toMatchObject({ jobId: 'j1', assessmentId: 'a1', pendingReports: 2, queueFull: null, consentRequired: null })
    expect(started.fastPath.urgency).toBe('high')
  })

  it('says who speaks the reply, and leaves the field out when not told', async () => {
    await api.startAssessment(CASE, { ...asked, speech: 'none' }, FALLBACK)
    expect(bodyOf(http.last()).speech).toBe('none')
    await api.startAssessment(CASE, asked, FALLBACK)
    expect(bodyOf(http.last())).not.toHaveProperty('speech')
    expect(bodyOf(http.last())).toMatchObject({ symptoms_confirmed: 'chest pain', symptom_sources: ['typed'] })
  })

  it('still returns the rules\' answer when the queue is full', async () => {
    http.answer(() => envelope(429, 'QUEUE_FULL', 'busy', { fast_path: { urgency: 'high' }, assessment_id: 'a1' }))
    // the envelope helper puts extras inside error; the API puts them beside it
    http.answer(() => ({ status: 429, data: { error: { code: 'QUEUE_FULL', message_localized: 'busy', retryable: true }, fast_path: { urgency: 'high' }, assessment_id: 'a1', pending_reports: 1 } }))
    const started = await api.startAssessment(CASE, asked, FALLBACK)
    expect(started.jobId).toBeNull()
    expect(started.fastPath.urgency).toBe('high')
    expect(started.queueFull.code).toBe('QUEUE_FULL')
    expect(started.consentRequired).toBeNull()
  })

  it('still returns the rules\' answer when consent is missing', async () => {
    http.answer(() => ({ status: 409, data: { error: { code: 'CONSENT_REQUIRED', message_localized: 'consent' }, fast_path: { urgency: null } } }))
    const started = await api.startAssessment(CASE, asked, FALLBACK)
    expect(started.consentRequired.code).toBe('CONSENT_REQUIRED')
    expect(started.queueFull).toBeNull()
  })

  it('fails when the refusal carries nothing the rules found', async () => {
    http.answer(() => envelope(500, 'INTERNAL_ERROR', 'oops'))
    await expect(api.startAssessment(CASE, asked, FALLBACK)).rejects.toMatchObject({ code: 'INTERNAL_ERROR' })
  })
})

describe('reading', () => {
  it('reads readiness whatever the status, because "unavailable" still has a body', async () => {
    http.answer(() => ({ status: 503, data: { status: 'degraded' } }))
    expect(await api.getReadiness()).toEqual({ status: 'degraded' })
  })

  it('reads labs, scans and the AI assist for a case', async () => {
    http.answer(() => ({ data: { ok: true } }))
    await api.getLabs(CASE, 'att', 'hi')
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/attachments/att/labs`)
    await api.listImaging(CASE, 'hi')
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/imaging`)
    await api.getAssist(CASE, 'hi')
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/assist`)
    expect(http.last().headers['Accept-Language']).toBe('hi')
  })

  it('builds picture addresses the browser can use directly', () => {
    expect(api.sliceUrl(CASE, 's1', 3)).toBe(`/api/v2/cases/${CASE}/imaging/s1/slices/3`)
    expect(api.sliceUrl(CASE, 's1', 3, 'lung & bone')).toBe(`/api/v2/cases/${CASE}/imaging/s1/slices/3?window=lung%20%26%20bone`)
    expect(api.exportUrl(CASE, 's1')).toBe(`/api/v2/cases/${CASE}/imaging/s1/export`)
  })

  it('previews exports and referrals with counts only', async () => {
    http.answer(() => ({ data: { counts: {} } }))
    await api.previewExport(CASE, 'en', FALLBACK)
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/export/preview`)
    await api.previewReferral(CASE, 'hi', FALLBACK)
    expect(http.last().params).toEqual({ language: 'hi' })
    http.answer(() => envelope(404, 'NOT_FOUND', 'gone'))
    await expect(api.previewReferral(CASE, 'hi', FALLBACK)).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })
})

describe('uploads and attachments', () => {
  it('upload one file at a time and report progress', async () => {
    const onProgress = vi.fn()
    http.answer((config) => {
      config.onUploadProgress({ loaded: 50, total: 200 })
      config.onUploadProgress({ loaded: 5, total: 0 }) // unknown size: no report
      return { status: 202, data: { attachment_id: 'att', stage: 'RECEIVING' } }
    })
    const file = new File(['abc'], 'scan.pdf', { type: 'application/pdf' })
    expect((await api.uploadAttachment(CASE, file, 'en', FALLBACK, { onProgress })).attachment_id).toBe('att')
    expect(onProgress).toHaveBeenCalledExactlyOnceWith(0.25)
    expect(http.last().headers['Idempotency-Key']).toBeTruthy()
    expect(http.last().data.get('file').name).toBe('scan.pdf')
    http.answer(() => envelope(413, 'FILE_TOO_LARGE', 'too big'))
    await expect(api.uploadAttachment(CASE, file, 'en', FALLBACK)).rejects.toMatchObject({ code: 'FILE_TOO_LARGE' })
  })

  it('read an attachment\'s status', async () => {
    http.answer(() => ({ data: { stage: 'READY' } }))
    expect((await api.getAttachment(CASE, 'att', 'en', FALLBACK)).stage).toBe('READY')
    http.answer(() => envelope(404, 'NOT_FOUND', 'gone'))
    await expect(api.getAttachment(CASE, 'att', 'en', FALLBACK)).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })

  it('remove an attachment, and treat "already gone" as removed', async () => {
    expect(await api.deleteAttachment(CASE, 'att')).toBe(true)
    http.answer(() => ({ status: 404, data: {} }))
    expect(await api.deleteAttachment(CASE, 'att')).toBe(true)
    http.answer(() => ({ status: 500, data: {} }))
    expect(await api.deleteAttachment(CASE, 'att')).toBe(false)
  })

  it('send a recording with its language first and a file name the server will accept', async () => {
    http.answer(() => ({ status: 202, data: { job_id: 'j' } }))
    await api.uploadRecording(CASE, new Blob(['x'], { type: 'audio/ogg;codecs=opus' }), 'hi', FALLBACK)
    const form = http.last().data
    expect([...form.keys()]).toEqual(['language', 'audio'])
    expect(form.get('audio').name).toBe('recording.ogg')
    expect(form.get('audio').type).toBe('audio/ogg')
    await api.uploadRecording(CASE, new Blob(['x']), 'hi', FALLBACK)
    expect(http.last().data.get('audio').name).toBe('recording.webm')
  })
})

describe('fetch based calls', () => {
  const reply = (body, init = {}) => new Response(body, init)

  it('ends the visit on the server and counts "already gone" as ended', async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    expect(await api.eraseCase(CASE, { keepalive: true })).toBe(true)
    expect(fetchMock).toHaveBeenCalledWith(`/api/v2/cases/${CASE}`, expect.objectContaining({ method: 'DELETE', keepalive: true }))
    fetchMock.mockResolvedValue(reply(null, { status: 404 }))
    expect(await api.eraseCase(CASE)).toBe(true)
    fetchMock.mockResolvedValue(reply(null, { status: 500 }))
    expect(await api.eraseCase(CASE)).toBe(false)
    fetchMock.mockRejectedValue(new Error('offline'))
    expect(await api.eraseCase(CASE)).toBe(false)
  })

  it('downloads the export after confirmation, with the file name the server chose', async () => {
    const fetchMock = vi.fn().mockImplementation(async () => reply('{}', { headers: { 'Content-Disposition': 'attachment; filename="case-AB12.json"' } }))
    vi.stubGlobal('fetch', fetchMock)
    const file = await api.downloadExport(CASE, 'en', FALLBACK)
    expect(file.filename).toBe('case-AB12.json')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ confirm: true })
    fetchMock.mockResolvedValue(reply('{}'))
    expect((await api.downloadExport(CASE, 'en', FALLBACK)).filename).toBe('healstation-case.json')
  })

  it('reports a refused or unreachable download in the worker\'s language', async () => {
    const fetchMock = vi.fn().mockResolvedValue(reply(JSON.stringify({ error: { code: 'FORBIDDEN', message_localized: 'not yours' } }), { status: 403 }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.downloadExport(CASE, 'en', FALLBACK)).rejects.toMatchObject({ code: 'FORBIDDEN', message: 'not yours' })
    fetchMock.mockResolvedValue(reply('not json', { status: 500 }))
    await expect(api.downloadReferral(CASE, 'en', 'PHC', FALLBACK)).rejects.toMatchObject({ code: 'NETWORK_ERROR' })
    fetchMock.mockRejectedValue(new Error('offline'))
    await expect(api.downloadReferral(CASE, 'en', 'PHC', FALLBACK)).rejects.toMatchObject({ message: FALLBACK })
  })

  it('downloads the referral slip for the destination the worker typed', async () => {
    const fetchMock = vi.fn().mockImplementation(async () => reply('%PDF', { headers: { 'Content-Disposition': 'attachment; filename="referral-9.pdf"' } }))
    vi.stubGlobal('fetch', fetchMock)
    expect((await api.downloadReferral(CASE, 'hi', '  District Hospital ', FALLBACK)).filename).toBe('referral-9.pdf')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ confirm: true, language: 'hi', destination: 'District Hospital' })
    await api.downloadReferral(CASE, 'hi', '   ', FALLBACK)
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).destination).toBeNull()
  })
})

describe('following a job', () => {
  const stream = (text) =>
    new Response(new ReadableStream({ start: (c) => { c.enqueue(new TextEncoder().encode(text)); c.close() } }), { headers: { 'Content-Type': 'text/event-stream' } })

  it('follows the event stream to the end and names each stage', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(stream(
      'event: progress\r\ndata: {"stage":"rules","progress":0.1}\r\n\r\n' +
      'event: progress\ndata: {"stage":"assessing"}\n\n' +
      'event: done\ndata: {"status":"SUCCEEDED","result":{"urgency":"low"}}\n\n',
    )))
    const stages = []
    const job = await api.watchJob('j1', 'hi', { onProgress: ({ stage }) => stages.push(stage) })
    expect(stages).toEqual(['rules', 'assessing'])
    expect(job).toMatchObject({ status: 'SUCCEEDED', result: { urgency: 'low' } })
  })

  it('polls when the stream is not available', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('no streaming')))
    let polls = 0
    http.answer(() => ({ data: ++polls < 3 ? { status: 'RUNNING', stage: 'assessing' } : { status: 'SUCCEEDED', result: {} } }))
    const progress = vi.fn()
    const pending = api.watchJob('j1', 'en', { onProgress: progress })
    await vi.advanceTimersByTimeAsync(2500)
    expect((await pending).status).toBe('SUCCEEDED')
    expect(progress).toHaveBeenCalledTimes(2)
    vi.useRealTimers()
  })

  it('polls when the stream ends without a result', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(stream('event: progress\ndata: {"stage":"rules"}\n\n')))
    http.answer(() => ({ data: { status: 'FAILED', error: { message_localized: 'failed' } } }))
    expect((await api.watchJob('j1', 'en')).status).toBe('FAILED')
  })

  it('stops when the visit ends', async () => {
    const controller = new AbortController()
    controller.abort()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('x', 'AbortError')))
    await expect(api.watchJob('j1', 'en', { signal: controller.signal })).rejects.toBeTruthy()
  })
})

describe('first aid, follow-ups and problem reports', () => {
  it('keeps the first-aid library in memory for the page\'s life', async () => {
    http.answer(() => ({ data: { guides: [{ id: 'bleeding' }] } }))
    await api.getFirstAidLibrary('mr', FALLBACK)
    await api.getFirstAidLibrary('mr', FALLBACK)
    expect(http.calls.filter((c) => c.url === '/api/v2/first-aid')).toHaveLength(1)
    http.answer(() => envelope(500, 'INTERNAL_ERROR', ''))
    await expect(api.getFirstAidLibrary('hi', FALLBACK)).rejects.toMatchObject({ message: FALLBACK })
    http.answer(() => ({ data: { guides: [] } }))
    await api.getFirstAidForCase(CASE, 'en', FALLBACK)
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/first-aid`)
  })

  it('sets, removes and closes a follow-up', async () => {
    await api.setFollowUp(CASE, '2026-06-03', 'en', FALLBACK)
    expect(http.last()).toMatchObject({ method: 'put', url: `/api/v2/cases/${CASE}/follow-up` })
    expect(bodyOf(http.last())).toEqual({ follow_up_on: '2026-06-03' })
    await api.setFollowUp(CASE, null, 'en', FALLBACK)
    expect(bodyOf(http.last())).toEqual({ follow_up_on: null })
    await api.recordOutcome(CASE, 'treated', 'en', FALLBACK)
    expect(bodyOf(http.last())).toEqual({ outcome: 'treated' })
    await api.listFollowUps('en', FALLBACK)
    expect(http.last().url).toBe('/api/v2/follow-ups')
    http.answer(() => envelope(422, 'FOLLOW_UP_DATE_INVALID', 'bad day'))
    await expect(api.setFollowUp(CASE, '2020-01-01', 'en', FALLBACK)).rejects.toMatchObject({ code: 'FOLLOW_UP_DATE_INVALID' })
    await expect(api.recordOutcome(CASE, 'x', 'en', FALLBACK)).rejects.toBeInstanceOf(api.ApiFailure)
    await expect(api.listFollowUps('en', FALLBACK)).rejects.toBeInstanceOf(api.ApiFailure)
  })

  it('previews a problem report before anything is kept, then sends it with a key', async () => {
    await api.previewProblemReport(CASE, 'a1', { symptoms: 'text', note: '' }, 'en', FALLBACK)
    expect(http.last().url).toBe(`/api/v2/cases/${CASE}/assessments/a1/problem-report/preview`)
    expect(bodyOf(http.last())).toEqual({ symptoms: 'text', note: null })
    expect(http.last().headers['Idempotency-Key']).toBeUndefined()
    await api.sendProblemReport(CASE, 'a1', { category: 'other', symptoms: 'text', note: 'n' }, 'en', FALLBACK)
    expect(bodyOf(http.last())).toEqual({ category: 'other', symptoms: 'text', note: 'n' })
    expect(http.last().headers['Idempotency-Key']).toBeTruthy()
    http.answer(() => envelope(404, 'NOT_FOUND', 'gone'))
    await expect(api.previewProblemReport(CASE, 'a1', { symptoms: 't' }, 'en', FALLBACK)).rejects.toMatchObject({ code: 'NOT_FOUND' })
    await expect(api.sendProblemReport(CASE, 'a1', { category: 'other', symptoms: 't' }, 'en', FALLBACK)).rejects.toMatchObject({ code: 'NOT_FOUND' })
  })
})
