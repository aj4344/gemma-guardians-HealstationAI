import { UrgencyBanner } from './styles.js'

const ICONS = { high: '🚨', medium: '⚠️', low: '✅' }

// The urgency is the one thing a worker who cannot see the screen must hear (FE-05): an emergency interrupts a screen
// reader (role=alert), the others wait for it to finish (role=status). The picture is decoration; the label says it.
export function UrgencyBannerView({ urgencyLevel, t }) {
  if (!ICONS[urgencyLevel]) return <UrgencyBanner $urgency={urgencyLevel} />
  return (
    <UrgencyBanner $urgency={urgencyLevel} role={urgencyLevel === 'high' ? 'alert' : 'status'}>
      <span aria-hidden="true">{ICONS[urgencyLevel]}</span> <strong>{t[`urgency_${urgencyLevel}_label`]}</strong>{' '}
      {t[`urgency_${urgencyLevel}_text`]}
    </UrgencyBanner>
  )
}
