import { FaPhoneAlt } from 'react-icons/fa'
import { sourceLabel } from './reasonSources.js'
import { ActionsBox, CallLink, ConflictBox, LabsBox, LabsTable } from './details.styles.js'
import { SourceChip } from './reasons.styles.js'

// What to do now, as a numbered checklist (CASE-02).
export function ActionList({ actions, t }) {
  if (!actions?.length) return null
  return (
    <ActionsBox data-testid="actions">
      <h5>{t.actions_title}</h5>
      <ol>
        {actions.map((action, index) => (
          <li key={`${index}-${action}`}>{action}</li>
        ))}
      </ol>
    </ActionsBox>
  )
}

// A HIGH result always offers the call, whoever raised it (rules, a report, or the model).
export function CallEmergency({ urgency, numbers, t }) {
  if (urgency !== 'high') return null
  const ambulance = numbers?.ambulance || '108'
  return (
    <CallLink href={`tel:${ambulance}`} data-testid="call-emergency">
      <FaPhoneAlt /> {t.emergency_call_button}
    </CallLink>
  )
}

// A value with no marker and no printed range is never called normal: nobody judged it.
const flagOf = (row) => {
  if (row.critical) return 'critical'
  if (row.flag === 'high' || row.flag === 'low' || row.flag === 'abnormal') return row.flag
  return row.flag === 'normal' ? 'normal' : 'unknown'
}

// The values read from the worker's reports, abnormal ones first and highlighted (CASE-02, PDF-03).
export function LabTable({ reports, t }) {
  const rows = (reports || []).flatMap((report) =>
    (report.results || []).map((row) => ({ ...row, attachmentId: report.attachment_id, old: report.summary?.old_result })),
  )
  if (!rows.length) return null
  const order = { critical: 0, high: 1, low: 1, abnormal: 1, unknown: 2, normal: 3 }
  rows.sort((a, b) => order[flagOf(a)] - order[flagOf(b)])
  const anyOld = rows.some((row) => row.old)
  return (
    <LabsBox data-testid="lab-table">
      <h5>{t.labs_title}</h5>
      {anyOld && <small>{t.labs_old_report}</small>}
      <LabsTable>
        <thead>
          <tr>
            <th>{t.labs_col_test}</th>
            <th>{t.labs_col_value}</th>
            <th>{t.labs_col_range}</th>
            <th>{t.labs_col_flag}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const flag = flagOf(row)
            return (
              <tr key={`${row.attachmentId}-${row.page}-${row.key}-${row.value_text}`} data-flag={flag}>
                <td>
                  {row.name || row.key}
                  <SourceChip>{sourceLabel(`report:${row.attachmentId}:p${row.page}`, t)}</SourceChip>
                </td>
                <td>
                  {row.value_text} {row.unit}
                </td>
                <td>{row.ref_text || '—'}</td>
                <td>{t[`lab_flag_${flag}`]}</td>
              </tr>
            )
          })}
        </tbody>
      </LabsTable>
    </LabsBox>
  )
}

// Which two sources disagreed (FUS-04). The urgency already uses the higher one; this tells the worker to check.
// The server writes each message in the visit's language.
export function ConflictNotice({ conflicts, t }) {
  if (!conflicts?.length) return null
  return (
    <ConflictBox data-testid="conflict-notice" role="note">
      <h5>{t.conflict_title}</h5>
      {conflicts.map((conflict) => (
        <p key={`${conflict.kind}-${conflict.between.join('-')}`}>{conflict.message}</p>
      ))}
    </ConflictBox>
  )
}
