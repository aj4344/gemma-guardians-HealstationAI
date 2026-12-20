import { useCallback, useEffect, useState } from 'react'
import { FaCalendarAlt } from 'react-icons/fa'
import { eraseCase, listFollowUps, recordOutcome, toFailure } from '../../api/v2.js'
import { DueItem, FollowUpBox, Problem, Row, SmallButton } from './followUp.styles.js'

const OUTCOMES = ['admitted', 'treated', 'referred_on', 'died', 'unknown']

// "Follow-ups waiting" on the home screen (CASE-04): the people this worker said they would see again, overdue
// first, with the pseudonym, age, sex and area that find them and nothing about their illness. One tap records
// how it went; that goes into the quality figures with no name and no link back (QA-03).
export function FollowUps({ language, refreshKey, t }) {
  const [items, setItems] = useState([])
  const [recorded, setRecorded] = useState({}) // case id → true once its outcome is saved
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try {
      const list = await listFollowUps(language, t.network_error)
      setItems(list.items)
      setError('')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
    }
  }, [language, t.network_error])

  useEffect(() => {
    load()
  }, [load, refreshKey])

  const record = async (caseId, outcome) => {
    try {
      await recordOutcome(caseId, outcome, language, t.network_error)
      setRecorded((previous) => ({ ...previous, [caseId]: true }))
      setError('')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
    }
  }

  const erase = async (caseId) => {
    await eraseCase(caseId)
    setItems((previous) => previous.filter((item) => item.case_id !== caseId))
  }

  if (error && items.length === 0) return <Problem role="alert">{t.followup_error}</Problem>
  if (items.length === 0) return null
  return (
    <FollowUpBox data-testid="follow-ups">
      <h3>
        <FaCalendarAlt /> {t.followup_list_title}
      </h3>
      <ul style={{ padding: 0, margin: 0 }}>
        {items.map((item) => (
          <DueItem key={item.case_id} $overdue={item.overdue} data-testid="follow-up-item">
            <strong>
              {item.pseudonym}
              {item.age != null && `, ${item.age}`}
              {item.sex && `, ${item.sex}`}
            </strong>
            {item.area && <small>{item.area}</small>}
            <small>
              {(item.overdue ? t.followup_overdue : t.followup_due).replace('{date}', item.follow_up_on)}
              {' · '}
              {t[`followup_urgency_${item.urgency || 'none'}`]}
            </small>
            {recorded[item.case_id] ? (
              <>
                <p role="status">{t.followup_recorded}</p>
                <SmallButton type="button" $danger onClick={() => erase(item.case_id)}>
                  {t.followup_erase_now}
                </SmallButton>
              </>
            ) : (
              <>
                <small>{t.followup_how}</small>
                <Row>
                  {OUTCOMES.map((outcome) => (
                    <SmallButton key={outcome} type="button" onClick={() => record(item.case_id, outcome)}>
                      {t[`outcome_${outcome}`]}
                    </SmallButton>
                  ))}
                </Row>
              </>
            )}
          </DueItem>
        ))}
      </ul>
      {error && <Problem role="alert">{error}</Problem>}
    </FollowUpBox>
  )
}
