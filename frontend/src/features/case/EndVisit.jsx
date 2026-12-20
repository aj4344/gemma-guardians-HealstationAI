import { FaEraser, FaSignOutAlt } from 'react-icons/fa'
import { EndButton, Notice } from './endVisit.styles.js'

// "End visit & erase": removes everything about this patient from the screen and from the server (PRIV-03, PRIV-07).
// When a follow-up day is set (CASE-04) there is also "End visit, keep for follow-up": the screen is cleared and the
// record stays until the follow-up is done or the record expires.
export function EndVisitButton({ onClick, onKeep, t }) {
  return (
    <>
      {onKeep && (
        <EndButton type="button" onClick={onKeep} data-testid="end-visit-keep">
          <FaSignOutAlt /> {t.followup_end_keep}
        </EndButton>
      )}
      <EndButton type="button" onClick={onClick}>
        <FaEraser /> {t.end_visit}
      </EndButton>
    </>
  )
}

export function IdleNotice({ kept = false, onDismiss, t }) {
  return (
    <Notice role="status">
      <span>{kept ? t.visit_cleared_idle_kept : t.visit_cleared_idle}</span>
      <button type="button" onClick={onDismiss}>{t.dismiss}</button>
    </Notice>
  )
}
