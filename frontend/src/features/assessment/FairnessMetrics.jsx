import { FairnessBadge, FairnessHeaderRow, FairnessMeta, FairnessRow, FairnessWidget } from './styles.js'

const formatParityMetric = (value) => {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return 'N/A';
  }
  return `${(value * 100).toFixed(1)}%`;
};

export function FairnessMetrics({ fairnessMetrics, message }) {
  return (
    <FairnessWidget>
      <FairnessHeaderRow>
        <strong>Fairness Metrics</strong>
        <FairnessBadge
          $status={(message.fairnessMetrics || fairnessMetrics).fairness_status || 'Review ⚠️'}
        >
          {(message.fairnessMetrics || fairnessMetrics).fairness_status || 'Review ⚠️'}
        </FairnessBadge>
      </FairnessHeaderRow>
      <FairnessMeta>
        Parity Score: {formatParityMetric((message.fairnessMetrics || fairnessMetrics).parity_score)}
        {' | '}
        Threshold: {formatParityMetric((message.fairnessMetrics || fairnessMetrics).parity_threshold)}
      </FairnessMeta>
      <FairnessRow>
        <span>Age Accuracy</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).group_accuracy || {}).age || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
      <FairnessRow>
        <span>Gender Accuracy</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).group_accuracy || {}).gender || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
      <FairnessRow>
        <span>Language Accuracy</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).group_accuracy || {}).language || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
      <FairnessRow>
        <span>Age Confidence</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).confidence_parity || {}).age || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
      <FairnessRow>
        <span>Gender Confidence</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).confidence_parity || {}).gender || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
      <FairnessRow>
        <span>Language Confidence</span>
        <span>
          {Object.entries(((message.fairnessMetrics || fairnessMetrics).confidence_parity || {}).language || {})
            .map(([group, value]) => `${group}: ${formatParityMetric(value)}`)
            .join(' | ') || 'N/A'}
        </span>
      </FairnessRow>
    </FairnessWidget>
  );
}
