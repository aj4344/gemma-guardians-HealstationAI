import { AssistBox, AssistFlag, AssistLabel, AssistLine } from './styles.js'

// What the AI said about one picture, always under the label that says what it is (INV-10): AI observations, not a
// diagnosis, to be reviewed by a clinician. Renders nothing while the assist is off or has said nothing.
export function AssistNotes({ assist, source }) {
  const items = (assist?.items || []).filter((item) => item.source === source)
  if (!items.length) return null
  return (
    <AssistBox data-testid="assist-notes" role="note">
      <AssistLabel>{assist.label}</AssistLabel>
      {items.map((item, index) => (
        <div key={index}>
          {item.urgent_flags.map((flag) => (
            <AssistFlag key={flag.flag} $high={flag.urgency === 'high'} data-testid="assist-flag">
              ⚠ {flag.text}
            </AssistFlag>
          ))}
          {item.observations.map((line, i) => (
            <AssistLine key={i}>{line}</AssistLine>
          ))}
        </div>
      ))}
    </AssistBox>
  )
}

// Shown while pictures are still being read.
export function AssistPending({ assist, t }) {
  if (!assist?.pending) return null
  return (
    <AssistLine as="p" role="status" data-testid="assist-pending">
      {t.assist_pending}
    </AssistLine>
  )
}
