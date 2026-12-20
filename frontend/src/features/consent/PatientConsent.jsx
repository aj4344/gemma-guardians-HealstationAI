import { useState } from 'react'
import { Agree, ConsentBox, Draft, LinkButton, NoticeText } from './styles.js'

// The notice to read to the patient, and the box the worker ticks once the patient has agreed (PRIV-05).
export function PatientConsent({ consent, emergencyException, t }) {
  const [open, setOpen] = useState(false)
  const { notice, noticeFailed, agreed, needed, toggle } = consent

  return (
    <ConsentBox $needed={needed} data-testid="consent">
      <h3>
        {t.consent_title}
        {notice && !notice.reviewed && <Draft>{t.consent_draft}</Draft>}
      </h3>

      {notice && (
        <>
          <LinkButton type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
            {open ? t.consent_hide_notice : t.consent_read_notice}
          </LinkButton>
          {open && (
            <NoticeText>
              <strong>{notice.title}</strong>
              {notice.points.map((point) => (
                <div key={point.heading}>
                  <strong>{point.heading}</strong>
                  <p>{point.text}</p>
                </div>
              ))}
            </NoticeText>
          )}
          <Agree>
            <input type="checkbox" checked={agreed} onChange={(event) => toggle(event.target.checked)} aria-invalid={needed} />
            <span>{notice.agreement}</span>
          </Agree>
        </>
      )}
      {noticeFailed && <p role="status">{t.consent_unavailable}</p>}

      <p>{t.consent_emergency_hint}</p>
      {emergencyException && <p role="status">{t.consent_emergency_used}</p>}
    </ConsentBox>
  )
}
