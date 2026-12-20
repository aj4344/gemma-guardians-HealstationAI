import { FaHeartbeat } from 'react-icons/fa'
import { Section, SectionTitle } from '../../components/layout.styles.js'
import { PatientConsent } from '../consent/PatientConsent.jsx'
import { DiagnosisButton, RecommendationBox, Spinner } from './styles.js'

export function SubmitSection({ confirmed, consent, emergencyException, handleSubmit, hasFiles, isGeneratingDiagnosis, isTranscribing, t, textInput, transcription }) {
  return (
    <Section>
      <SectionTitle>{t.step3_title}</SectionTitle>

      {/* Recommendation for better analysis */}
      {(transcription || textInput) && !hasFiles && (
        <RecommendationBox>
          <strong>{t.recommendation_title}</strong>
          <p>{t.recommendation_text}</p>
        </RecommendationBox>
      )}

      {!confirmed && <p role="status">{t.transcript_needs_confirm}</p>}

      <PatientConsent consent={consent} emergencyException={emergencyException} t={t} />

      <DiagnosisButton
        onClick={handleSubmit}
        disabled={isGeneratingDiagnosis || isTranscribing || !confirmed || (!transcription && !textInput)}
        $ready={(transcription || textInput) && !isGeneratingDiagnosis}
      >
        {isGeneratingDiagnosis ? (
          <>
            <Spinner />
            {t.processing}
          </>
        ) : (
          <>
            <FaHeartbeat />
            {t.diagnosis_button}
          </>
        )}
      </DiagnosisButton>
    </Section>
  );
}
