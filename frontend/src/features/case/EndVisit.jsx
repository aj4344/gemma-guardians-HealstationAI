import { FaEraser } from 'react-icons/fa'
import { EndButton, Notice } from './endVisit.styles.js'

// "End visit & erase": removes everything about this patient from the screen and from the server (PRIV-03, PRIV-07).
export function EndVisitButton({ onClick, t }) {
  return (
    <EndButton type="button" onClick={onClick}>
      <FaEraser /> {t.end_visit}
    </EndButton>
  )
}

export function IdleNotice({ onDismiss, t }) {
  return (
    <Notice role="status">
      <span>{t.visit_cleared_idle}</span>
      <button type="button" onClick={onDismiss}>{t.dismiss}</button>
    </Notice>
  )
}
