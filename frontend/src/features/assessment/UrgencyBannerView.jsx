import { UrgencyBanner } from './styles.js'

export function UrgencyBannerView({ urgencyLevel, t }) {
  return (
    <UrgencyBanner $urgency={urgencyLevel}>
      {urgencyLevel === 'high' && (
        <>
          🚨 <strong>{t.urgency_high_label}</strong> {t.urgency_high_text}
        </>
      )}
      {urgencyLevel === 'medium' && (
        <>
          ⚠️ <strong>{t.urgency_medium_label}</strong> {t.urgency_medium_text}
        </>
      )}
      {urgencyLevel === 'low' && (
        <>
          ✅ <strong>{t.urgency_low_label}</strong> {t.urgency_low_text}
        </>
      )}
    </UrgencyBanner>
  );
}
