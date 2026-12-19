import { UrgencyBanner } from './styles.js'

export function UrgencyBannerView({ urgencyLevel }) {
  return (
    <UrgencyBanner $urgency={urgencyLevel}>
      {urgencyLevel === 'high' && (
        <>
          🚨 <strong>HIGH URGENCY:</strong> Seek immediate medical attention. Visit emergency room or call emergency services if symptoms worsen.
        </>
      )}
      {urgencyLevel === 'medium' && (
        <>
          ⚠️ <strong>MEDIUM URGENCY:</strong> Consult with a specialist within 24-48 hours. Monitor symptoms closely.
        </>
      )}
      {urgencyLevel === 'low' && (
        <>
          ✅ <strong>LOW URGENCY:</strong> Routine consultation recommended. Schedule appointment at your convenience.
        </>
      )}
    </UrgencyBanner>
  );
}
