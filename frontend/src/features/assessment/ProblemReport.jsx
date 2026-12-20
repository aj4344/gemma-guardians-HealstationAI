import { useState } from 'react'
import { previewProblemReport, sendProblemReport, toFailure } from '../../api/v2.js'
import { ErrorMessage } from './styles.js'
import { Buttons, ReportBox, ReportButton, Warning } from './problemReport.styles.js'

const CATEGORIES = ['urgency_too_low', 'urgency_too_high', 'reasons_wrong', 'language_wrong', 'other']

// "Report a problem with this assessment" (QA-04). The worker sees the symptom text as it will be kept, with phone
// numbers, dates and ID numbers already removed, and takes out any name or place before sending. The report is
// kept on this device for the medical officer; it carries no case number. Nothing is stored in the browser.
export function ProblemReport({ caseId, assessmentId, symptoms, language, t }) {
  const [stage, setStage] = useState('idle') // idle | editing | sent
  const [category, setCategory] = useState('urgency_too_low')
  const [text, setText] = useState('')
  const [note, setNote] = useState('')
  const [keptDays, setKeptDays] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  if (!caseId || !assessmentId) return null

  const open = async () => {
    setBusy(true)
    setError('')
    try {
      const preview = await previewProblemReport(caseId, assessmentId, { symptoms }, language, t.network_error)
      setText(preview.snapshot.inputs.symptoms)
      setKeptDays(preview.kept_days)
      setStage('editing')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
    } finally {
      setBusy(false)
    }
  }

  const send = async () => {
    setBusy(true)
    setError('')
    try {
      const saved = await sendProblemReport(caseId, assessmentId, { category, symptoms: text, note }, language, t.network_error)
      setKeptDays(saved.kept_days)
      setStage('sent')
      setText('')
      setNote('')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
    } finally {
      setBusy(false)
    }
  }

  const cancel = () => {
    setStage('idle')
    setText('')
    setNote('')
    setError('')
  }

  return (
    <ReportBox data-testid="problem-report">
      {stage === 'idle' && (
        <ReportButton type="button" disabled={busy} onClick={open}>
          {t.report_problem_button}
        </ReportButton>
      )}
      {stage === 'editing' && (
        <div>
          <h5>{t.report_problem_title}</h5>
          <label htmlFor={`report-category-${assessmentId}`}>{t.report_problem_category}</label>
          <select id={`report-category-${assessmentId}`} value={category} onChange={(event) => setCategory(event.target.value)}>
            {CATEGORIES.map((value) => (
              <option key={value} value={value}>
                {t[`report_problem_cat_${value}`]}
              </option>
            ))}
          </select>
          <label htmlFor={`report-symptoms-${assessmentId}`}>{t.report_problem_symptoms}</label>
          <Warning>{t.report_problem_names_warning}</Warning>
          <textarea id={`report-symptoms-${assessmentId}`} value={text} maxLength={4000} onChange={(event) => setText(event.target.value)} />
          <label htmlFor={`report-note-${assessmentId}`}>{t.report_problem_note}</label>
          <textarea id={`report-note-${assessmentId}`} value={note} maxLength={500} onChange={(event) => setNote(event.target.value)} />
          <Buttons>
            <ReportButton type="button" $primary disabled={busy} onClick={send}>
              {t.report_problem_send}
            </ReportButton>
            <ReportButton type="button" disabled={busy} onClick={cancel}>
              {t.report_problem_cancel}
            </ReportButton>
          </Buttons>
        </div>
      )}
      {stage === 'sent' && (
        <p role="status" data-testid="problem-report-saved">
          {t.report_problem_saved.replace('{days}', String(keptDays))}
        </p>
      )}
      {error && <ErrorMessage role="alert">{error}</ErrorMessage>}
    </ReportBox>
  )
}
