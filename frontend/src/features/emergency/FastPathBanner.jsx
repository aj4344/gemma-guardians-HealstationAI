import { FaExclamationTriangle, FaPhoneAlt } from 'react-icons/fa'
import { Banner, BannerActions, BannerReasons, CallButton } from './styles.js'

// The result of the safety rules, shown as soon as the server has it (INV-1) — before the full assessment
// finishes, and before the worker has confirmed a transcript. Only a firing rule produces a banner: when
// none fired there is nothing to show, and certainly not "low".
export function FastPathBanner({ fastPath, t, waiting = false }) {
  if (!fastPath || fastPath.urgency !== 'high') return null
  const numbers = fastPath.emergency_action_block?.emergency_numbers || {}
  const ambulance = numbers.ambulance || '108'
  const actions = fastPath.emergency_action_block?.immediate_actions || []

  return (
    <Banner role="alert" data-testid="fast-path-banner">
      <h3>
        <FaExclamationTriangle /> {t.emergency_banner_title}
      </h3>
      {fastPath.reasons?.length > 0 && (
        <BannerReasons>
          {fastPath.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </BannerReasons>
      )}
      {actions.length > 0 && (
        <BannerReasons>
          {actions.map((action) => (
            <li key={action}>{action}</li>
          ))}
        </BannerReasons>
      )}
      <BannerActions>
        <CallButton href={`tel:${ambulance}`}>
          <FaPhoneAlt /> {t.emergency_call_button}
        </CallButton>
        {waiting && <small>{t.emergency_assessing}</small>}
      </BannerActions>
    </Banner>
  )
}
