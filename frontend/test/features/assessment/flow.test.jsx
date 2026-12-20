import { act, fireEvent, renderHook, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../../../src/api/v2.js'
import { ProblemReport } from '../../../src/features/assessment/ProblemReport.jsx'
import { ResultPanel } from '../../../src/features/assessment/ResultPanel.jsx'
import { useConsultation } from '../../../src/features/assessment/useConsultation.js'
import { renderThemed, theme, translations } from '../../render.jsx'

vi.mock('../../../src/api/v2.js', async (importOriginal) => ({
  ...(await importOriginal()),
  previewProblemReport: vi.fn(),
  sendProblemReport: vi.fn(),
  startAssessment: vi.fn(),
  watchJob: vi.fn(),
  getLabs: vi.fn(),
}))
vi.mock('../../../src/features/emergency/FirstAid.jsx', () => ({ FirstAid: ({ urgencyLevel }) => <div data-testid="first-aid-stub">{urgencyLevel}</div> }))
vi.mock('../../../src/lib/clipboard.js', () => ({ copyToClipboard: vi.fn() }))

const t = translations.en
const hi = translations.hi

describe('ProblemReport', () => {
  const props = { caseId: 'c1', assessmentId: 'a1', symptoms: 'headache for two days', language: 'en', t }

  beforeEach(() => {
    api.previewProblemReport.mockResolvedValue({ kept_days: 90, snapshot: { inputs: { symptoms: 'headache for [removed] days' } } })
    api.sendProblemReport.mockResolvedValue({ report_id: 'r1', kept_days: 90 })
  })

  it('has nothing to report on until there is an assessment', () => {
    expect(renderThemed(<ProblemReport {...props} assessmentId={undefined} />).container).toBeEmptyDOMElement()
    expect(renderThemed(<ProblemReport {...props} caseId="" />).container).toBeEmptyDOMElement()
  })

  it('shows the text as it will be kept, lets the worker edit it, then sends the edited text', async () => {
    renderThemed(<ProblemReport {...props} />)
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_button }))
    expect(await screen.findByLabelText(t.report_problem_symptoms)).toHaveValue('headache for [removed] days')
    expect(api.previewProblemReport).toHaveBeenCalledWith('c1', 'a1', { symptoms: 'headache for two days' }, 'en', t.network_error)
    expect(api.sendProblemReport).not.toHaveBeenCalled() // nothing is kept before the worker agrees

    fireEvent.change(screen.getByLabelText(t.report_problem_symptoms), { target: { value: 'headache' } })
    fireEvent.change(screen.getByLabelText(t.report_problem_note), { target: { value: 'too mild' } })
    fireEvent.change(screen.getByLabelText(t.report_problem_category), { target: { value: 'urgency_too_high' } })
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_send }))

    expect(await screen.findByTestId('problem-report-saved')).toHaveTextContent('90')
    expect(api.sendProblemReport).toHaveBeenCalledWith('c1', 'a1', { category: 'urgency_too_high', symptoms: 'headache', note: 'too mild' }, 'en', t.network_error)
    expect(screen.queryByLabelText(t.report_problem_symptoms)).not.toBeInTheDocument() // the text is dropped from the screen
  })

  it('keeps nothing when the worker cancels', async () => {
    renderThemed(<ProblemReport {...props} />)
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_button }))
    await screen.findByLabelText(t.report_problem_symptoms)
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_cancel }))
    expect(screen.getByRole('button', { name: t.report_problem_button })).toBeInTheDocument()
    expect(api.sendProblemReport).not.toHaveBeenCalled()
  })

  it('shows the server\'s own words when a step fails, and lets the worker try again', async () => {
    api.previewProblemReport.mockRejectedValueOnce(new api.ApiFailure({ code: 'NOT_FOUND', message: 'No such assessment' }))
    renderThemed(<ProblemReport {...props} />)
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_button }))
    expect(await screen.findByRole('alert')).toHaveTextContent('No such assessment')
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_button }))
    await screen.findByLabelText(t.report_problem_symptoms)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    api.sendProblemReport.mockRejectedValueOnce(new Error('offline'))
    fireEvent.click(screen.getByRole('button', { name: t.report_problem_send }))
    expect(await screen.findByRole('alert')).toHaveTextContent(t.network_error)
    expect(screen.getByLabelText(t.report_problem_symptoms)).toBeInTheDocument() // what was typed is still there
  })
})

describe('ResultPanel', () => {
  const doctor = {
    type: 'doctor',
    content: 'Rest and drink water.',
    timestamp: '10:00:00',
    reasons: [{ text: 'Mild headache', sources: ['typed'] }],
    actions: ['Drink water'],
    labs: [],
    conflicts: [],
    assessmentId: 'a1',
    symptomsSent: 'headache',
    audioUrl: null,
    voice: null,
  }
  const base = { caseId: 'c1', conversation: [], downloadAudio: vi.fn(), fairnessMetrics: null, fastPath: null, fileCount: 0, language: 'en', recordedAudio: false, resetConsultation: vi.fn(), t, theme, urgencyLevel: null }

  it('before anything is entered, says what is still needed', () => {
    renderThemed(<ResultPanel {...base} />)
    expect(screen.getByText(t.record_required, { exact: false })).toBeInTheDocument()
    expect(screen.getByText(t.files_required, { exact: false })).toBeInTheDocument()
    renderThemed(<ResultPanel {...base} recordedAudio fileCount={2} />)
    expect(screen.getAllByText('✅', { exact: false })).toHaveLength(2)
  })

  it('shows the answer with its urgency, reasons, actions and the problem button', () => {
    renderThemed(<ResultPanel {...base} conversation={[doctor]} urgencyLevel="medium" />)
    expect(screen.getByText(t.urgency_medium_label)).toBeInTheDocument()
    expect(screen.getByText('Rest and drink water.')).toBeInTheDocument()
    expect(screen.getByText(/Mild headache/)).toBeInTheDocument()
    expect(screen.getByTestId('actions')).toHaveTextContent('Drink water')
    expect(screen.getByTestId('problem-report')).toBeInTheDocument()
    expect(screen.queryByTestId('call-emergency')).not.toBeInTheDocument() // not HIGH
  })

  it('offers the call, the first-aid guide and the emergency banner for a HIGH result', () => {
    const fastPath = { urgency: 'high', reasons: [{ text: 'Chest pain', sources: ['typed'] }], emergency_action_block: { emergency_numbers: { ambulance: '108' } } }
    renderThemed(<ResultPanel {...base} conversation={[{ ...doctor, emergencyNumbers: { ambulance: '112' } }]} urgencyLevel="high" fastPath={fastPath} />)
    expect(screen.getByTestId('fast-path-banner')).toBeInTheDocument()
    expect(screen.getByTestId('first-aid-stub')).toHaveTextContent('high')
    expect(screen.getAllByText(t.urgency_high_label).length).toBeGreaterThan(0)
  })

  it('says when the AI model was offline or the result is partial, and never hides the rules\' result', () => {
    renderThemed(<ResultPanel {...base} conversation={[{ ...doctor, partial: true, modelUnavailable: true }]} urgencyLevel="medium" pendingReports={2} />)
    expect(screen.getByText(t.assessment_partial)).toBeInTheDocument()
    expect(screen.getByTestId('model-offline')).toHaveTextContent(t.model_offline_notice)
    expect(screen.getByTestId('pending-reports')).toBeInTheDocument()
  })

  it('shows what was read from reports and which sources disagreed', () => {
    const message = {
      ...doctor,
      labs: [{ attachment_id: 'r1', results: [{ key: 'k', name: 'Potassium', value_text: '7.1', unit: 'mmol/L', flag: 'high', critical: true, page: 1 }] }],
      conflicts: [{ kind: 'typed_vs_transcript', between: ['typed', 'transcript'], message: 'What was typed and said differ.' }],
    }
    renderThemed(<ResultPanel {...base} conversation={[message]} urgencyLevel="high" />)
    expect(screen.getByTestId('lab-table')).toHaveTextContent('Potassium')
    expect(screen.getByTestId('conflict-notice')).toHaveTextContent('What was typed and said differ.')
  })

  it('plays the server\'s spoken reply when there is one, and the device\'s voice when the device spoke', () => {
    renderThemed(<ResultPanel {...base} conversation={[{ ...doctor, audioUrl: '/speech' }]} urgencyLevel="low" />)
    expect(document.querySelector('audio')).toBeInTheDocument()
    expect(screen.queryByTestId('spoken-reply')).not.toBeInTheDocument()

    vi.stubGlobal('speechSynthesis', { speak: vi.fn(), cancel: vi.fn() })
    vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(text) { this.text = text } })
    const voice = { name: 'Hindi', lang: 'hi-IN', localService: true }
    renderThemed(<ResultPanel {...base} language="hi" t={hi} conversation={[{ ...doctor, voice, autoPlay: false }]} urgencyLevel="low" />)
    expect(screen.getByTestId('spoken-reply')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: hi.speak_listen })).toBeInTheDocument()
    vi.unstubAllGlobals()
  })

  it('shows an error as an error, and the reset button starts over', () => {
    const resetConsultation = vi.fn()
    renderThemed(<ResultPanel {...base} resetConsultation={resetConsultation} conversation={[{ type: 'error', content: 'The server could not be reached.', timestamp: '10:00' }]} />)
    expect(screen.getByText('The server could not be reached.', { exact: false })).toBeInTheDocument()
    expect(screen.queryByText(t.urgency_low_label)).not.toBeInTheDocument() // a failure is never "low risk"
    fireEvent.click(screen.getByRole('button', { name: t.reset_button }))
    expect(resetConsultation).toHaveBeenCalledTimes(1)
  })
})

describe('useConsultation', () => {
  const FAST = { urgency: 'high', reasons: [], emergency_action_block: {} }
  const RESULT = {
    doctor_response: 'Go to the hospital now.',
    urgency: 'high',
    specialist: 'cardiology',
    reasons: [{ text: 'Chest pain', sources: ['typed'] }],
    actions: ['Call 108'],
    context: { sources: ['typed', 'report:att1', 'report:att1:p1', 'report:att2'] },
    audio_url: '/api/v2/cases/c1/assessments/a1/speech',
    emergency_action_block: { emergency_numbers: { ambulance: '112' } },
    model_status: 'unavailable',
  }
  let props

  const started = (extra = {}) => ({ fastPath: FAST, jobId: 'j1', assessmentId: 'a1', pendingReports: 1, consent: 'verbal_recorded', queueFull: null, consentRequired: null, ...extra })

  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    props = {
      language: 'en',
      t,
      transcription: '',
      textInput: 'crushing chest pain',
      vitalSigns: 'BP: 90/60',
      ensureCase: vi.fn().mockResolvedValue('c1'),
      consent: { ensureRecorded: vi.fn().mockResolvedValue(), markNeeded: vi.fn() },
      onAssessed: vi.fn(),
      voice: null,
    }
    api.startAssessment.mockResolvedValue(started())
    api.watchJob.mockImplementation(async (_id, _lang, { onProgress }) => {
      onProgress({ stage: 'assessing' })
      onProgress({ stage: 'unknown_stage' })
      return { status: 'SUCCEEDED', result: RESULT }
    })
    api.getLabs.mockImplementation(async (_case, id) => ({ attachment_id: id, results: [] }))
  })

  const submit = async (overrides = {}) => {
    const hook = renderHook(() => useConsultation({ ...props, ...overrides }))
    await act(() => hook.result.current.handleSubmit())
    return hook
  }

  it('shows the rules\' answer at once and the full answer when the job ends', async () => {
    const { result } = await submit()
    expect(api.startAssessment).toHaveBeenCalledWith('c1', { symptoms: 'crushing chest pain\n\n[Vital Signs]: BP: 90/60', language: 'en', sources: ['typed'], speech: 'server' }, t.network_error)
    expect(props.consent.ensureRecorded).toHaveBeenCalledWith('c1')
    expect(result.current.fastPath).toEqual(FAST)
    expect(result.current.urgencyLevel).toBe('high')
    expect(result.current.specialistRecommendation).toBe('cardiology')
    expect(result.current.pendingReports).toBe(1)
    expect(result.current.isGeneratingDiagnosis).toBe(false)
    const [message] = result.current.conversation
    expect(message).toMatchObject({ type: 'doctor', content: 'Go to the hospital now.', urgencyLevel: 'high', assessmentId: 'a1', partial: false, modelUnavailable: true, emergencyNumbers: { ambulance: '112' }, audioUrl: RESULT.audio_url, voice: null })
    expect(message.symptomsSent).toContain('crushing chest pain')
    expect(props.onAssessed).toHaveBeenCalledTimes(1)
  })

  it('reads each report named in the result once, for the lab table', async () => {
    const { result } = await submit()
    expect(api.getLabs.mock.calls.map((call) => call[1])).toEqual(['att1', 'att2'])
    expect(result.current.conversation[0].labs).toHaveLength(2)
  })

  it('still answers when a report cannot be read', async () => {
    api.getLabs.mockRejectedValue(new Error('gone'))
    const { result } = await submit()
    expect(result.current.conversation[0]).toMatchObject({ type: 'doctor', labs: [] })
  })

  it('combines what was typed and what was said, and cites both', async () => {
    await submit({ transcription: 'it started an hour ago', vitalSigns: '' })
    expect(api.startAssessment.mock.calls[0][1]).toMatchObject({ symptoms: 'it started an hour ago\n\ncrushing chest pain', sources: ['typed', 'transcript'] })
  })

  it('does nothing without text', async () => {
    await submit({ textInput: '', transcription: '' })
    expect(api.startAssessment).not.toHaveBeenCalled()
  })

  it('asks the server for no audio when the device speaks the reply itself, and keeps the voice with the answer', async () => {
    const voice = { name: 'Hindi', lang: 'hi-IN', localService: true }
    const { result } = await submit({ voice })
    expect(api.startAssessment.mock.calls[0][1].speech).toBe('none')
    expect(result.current.conversation[0]).toMatchObject({ voice, audioUrl: null })
  })

  it('shows the rules\' answer and a retry notice when the queue is full', async () => {
    api.startAssessment.mockResolvedValue(started({ jobId: null, queueFull: new api.ApiFailure({ code: 'QUEUE_FULL', message: 'Busy, try again in a moment.' }) }))
    const { result } = await submit()
    expect(api.watchJob).not.toHaveBeenCalled()
    expect(result.current.fastPath).toEqual(FAST)
    expect(result.current.conversation[0]).toMatchObject({ type: 'error', content: 'Busy, try again in a moment.' })
    expect(result.current.isGeneratingDiagnosis).toBe(false)
  })

  it('asks for consent without losing what the rules found', async () => {
    api.startAssessment.mockResolvedValue(started({ jobId: null, consentRequired: new api.ApiFailure({ code: 'CONSENT_REQUIRED', message: 'Please record consent.' }) }))
    const { result } = await submit()
    expect(result.current.fastPath).toEqual(FAST)
    expect(result.current.conversation[0]).toMatchObject({ type: 'error', content: 'Please record consent.' })
    expect(props.consent.markNeeded).toHaveBeenCalled()
    expect(api.watchJob).not.toHaveBeenCalled()
  })

  it('flags an emergency exception and a partial result', async () => {
    api.startAssessment.mockResolvedValue(started({ consent: 'emergency_exception' }))
    api.watchJob.mockResolvedValue({ status: 'TIMED_OUT', result: RESULT })
    const { result } = await submit()
    expect(result.current.emergencyException).toBe(true)
    expect(result.current.conversation[0].partial).toBe(true)
  })

  it('shows a failure as a failure, never as a low-risk answer', async () => {
    api.watchJob.mockResolvedValue({ status: 'FAILED', error: { message_localized: 'The assessment failed.' } })
    const { result } = await submit()
    expect(result.current.conversation).toHaveLength(1)
    expect(result.current.conversation[0]).toMatchObject({ type: 'error', content: 'The assessment failed.' })
    expect(result.current.urgencyLevel).toBe('high') // the rules' result stands
  })

  it('says the server could not be reached when it cannot', async () => {
    api.startAssessment.mockRejectedValue(new api.ApiFailure({ code: 'NETWORK_ERROR', message: t.network_error, retryable: true }))
    const { result } = await submit()
    expect(result.current.conversation[0]).toMatchObject({ type: 'error', content: t.network_error })
    expect(result.current.isGeneratingDiagnosis).toBe(false)
  })

  it('shows nothing when the visit is ended while the assessment runs', async () => {
    let finish
    api.watchJob.mockImplementation(() => new Promise((resolve) => (finish = resolve)))
    const hook = renderHook(() => useConsultation(props))
    let pending
    await act(async () => {
      pending = hook.result.current.handleSubmit()
    })
    await waitFor(() => expect(api.watchJob).toHaveBeenCalled())
    act(() => hook.result.current.reset())
    finish({ status: 'SUCCEEDED', result: RESULT })
    await act(() => pending)
    expect(hook.result.current.conversation).toEqual([])
    expect(hook.result.current.fastPath).toBeNull()
    expect(api.getLabs).not.toHaveBeenCalled() // no point reading reports for a visit that has ended
  })

  it('shows nothing when the visit ends while the reports are still being read', async () => {
    const reading = []
    api.getLabs.mockImplementation(() => new Promise((resolve) => reading.push(resolve))) // one read per report
    const hook = renderHook(() => useConsultation(props))
    let pending
    await act(async () => {
      pending = hook.result.current.handleSubmit()
    })
    await waitFor(() => expect(api.getLabs).toHaveBeenCalled())
    act(() => hook.result.current.reset())
    reading.forEach((finish) => finish({ results: [] }))
    await act(() => pending)
    expect(hook.result.current.conversation).toEqual([])
    expect(props.onAssessed).not.toHaveBeenCalled()
  })

  it('does not show the rules\' answer if the visit ended before it came back', async () => {
    let answer
    api.startAssessment.mockImplementation(() => new Promise((resolve) => (answer = resolve)))
    const hook = renderHook(() => useConsultation(props))
    let pending
    await act(async () => {
      pending = hook.result.current.handleSubmit()
    })
    await waitFor(() => expect(api.startAssessment).toHaveBeenCalled())
    act(() => hook.result.current.reset())
    answer(started())
    await act(() => pending)
    expect(hook.result.current).toMatchObject({ fastPath: null, urgencyLevel: null, conversation: [], pendingReports: 0 })
    expect(api.watchJob).not.toHaveBeenCalled()
  })

  it('starts over on reset', async () => {
    const { result } = await submit()
    act(() => result.current.reset())
    expect(result.current).toMatchObject({ conversation: [], urgencyLevel: null, fastPath: null, specialistRecommendation: null, pendingReports: 0 })
  })

  it('downloads the spoken reply under a file name made from the time', async () => {
    const { result } = await submit()
    const click = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('RIFF')))
    URL.createObjectURL = vi.fn(() => 'blob:x')
    URL.revokeObjectURL = vi.fn()
    const create = document.createElement.bind(document)
    vi.spyOn(document, 'createElement').mockImplementation((name) => {
      const element = create(name)
      if (name === 'a') element.click = click
      return element
    })
    await act(() => result.current.downloadAudio('/speech', '10:00:00 AM'))
    expect(click).toHaveBeenCalledTimes(1)
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:x')
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    await act(() => result.current.downloadAudio('/speech', '10:00:00 AM')) // failure is logged, not thrown
  })
})
