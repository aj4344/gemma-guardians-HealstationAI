import { FairnessBadge, FairnessHeaderRow, FairnessMeta, FairnessRow, FairnessWidget } from './styles.js'

const formatParityMetric = (value, notAvailable) => {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return notAvailable;
  }
  return `${(value * 100).toFixed(1)}%`;
};

const ROWS = [
  ['group_accuracy', 'age', 'fairness_age_accuracy'],
  ['group_accuracy', 'gender', 'fairness_gender_accuracy'],
  ['group_accuracy', 'language', 'fairness_language_accuracy'],
  ['confidence_parity', 'age', 'fairness_age_confidence'],
  ['confidence_parity', 'gender', 'fairness_gender_confidence'],
  ['confidence_parity', 'language', 'fairness_language_confidence'],
];

export function FairnessMetrics({ fairnessMetrics, message, t }) {
  const metrics = message.fairnessMetrics || fairnessMetrics;
  const na = t.not_available;
  const status = metrics.fairness_status || t.fairness_review;
  return (
    <FairnessWidget>
      <FairnessHeaderRow>
        <strong>{t.fairness_title}</strong>
        <FairnessBadge $status={status}>{status}</FairnessBadge>
      </FairnessHeaderRow>
      <FairnessMeta>
        {t.fairness_parity}: {formatParityMetric(metrics.parity_score, na)}
        {' | '}
        {t.fairness_threshold}: {formatParityMetric(metrics.parity_threshold, na)}
      </FairnessMeta>
      {ROWS.map(([table, dimension, label]) => (
        <FairnessRow key={label}>
          <span>{t[label]}</span>
          <span>
            {Object.entries((metrics[table] || {})[dimension] || {})
              .map(([group, value]) => `${group}: ${formatParityMetric(value, na)}`)
              .join(' | ') || na}
          </span>
        </FairnessRow>
      ))}
    </FairnessWidget>
  );
}
