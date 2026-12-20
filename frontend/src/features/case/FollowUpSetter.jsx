import { useEffect, useState } from 'react'
import { FaCalendarCheck } from 'react-icons/fa'
import { setFollowUp, toFailure } from '../../api/v2.js'
import { FollowUpBox, Problem, Row, SmallButton } from './followUp.styles.js'

// The calendar day in India, which is how the server counts "today" (the retention window is in India time too).
const dayFromNow = (days) =>
  new Date(Date.now() + days * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })

// "Follow-up visit" (CASE-04): the worker picks the day to see the patient again. Setting a day is what lets
// the visit end without erasing the record; the server refuses a day outside the record's life.
export function FollowUpSetter({ caseId, language, onChange, t }) {
  const [day, setDay] = useState('')
  const [saved, setSaved] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setDay('')
    setSaved(null)
    setError('')
    onChange(false)
  }, [caseId]) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (value) => {
    setBusy(true)
    setError('')
    try {
      const state = await setFollowUp(caseId, value || null, language, t.network_error)
      setSaved(state.follow_up_on)
      setDay(state.follow_up_on || '')
      onChange(Boolean(state.follow_up_on))
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
    } finally {
      setBusy(false)
    }
  }

  if (!caseId) return null
  return (
    <FollowUpBox data-testid="follow-up-setter">
      <h3>
        <FaCalendarCheck /> {t.followup_title}
      </h3>
      <p>{t.followup_help}</p>
      <Row>
        <SmallButton type="button" disabled={busy} onClick={() => save(dayFromNow(1))}>
          {t.followup_tomorrow}
        </SmallButton>
        <SmallButton type="button" disabled={busy} onClick={() => save(dayFromNow(3))}>
          {t.followup_in_3}
        </SmallButton>
        <SmallButton type="button" disabled={busy} onClick={() => save(dayFromNow(7))}>
          {t.followup_in_7}
        </SmallButton>
      </Row>
      <Row>
        <label htmlFor="follow-up-day">{t.followup_day}</label>
        <input id="follow-up-day" type="date" value={day} onChange={(event) => setDay(event.target.value)} />
        <SmallButton type="button" disabled={busy || !day} onClick={() => save(day)}>
          {t.followup_save}
        </SmallButton>
        {saved && (
          <SmallButton type="button" $danger disabled={busy} onClick={() => save(null)}>
            {t.followup_clear}
          </SmallButton>
        )}
      </Row>
      {saved && (
        <p role="status" data-testid="follow-up-saved">
          {t.followup_set.replace('{date}', saved)}
        </p>
      )}
      {error && <Problem role="alert">{error}</Problem>}
    </FollowUpBox>
  )
}
