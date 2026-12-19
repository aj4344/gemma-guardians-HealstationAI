import { FaHeartbeat } from 'react-icons/fa'
import { Section, SectionTitle } from '../../components/layout.styles.js'
import { DiagnosisButton, RecommendationBox, Spinner } from './styles.js'

export function SubmitSection({ handleSubmit, isGeneratingDiagnosis, isTranscribing, medicalFiles, t, textInput, transcription }) {
  return (
    <Section>
      <SectionTitle>{t.step3_title}</SectionTitle>

      {/* Recommendation for better analysis */}
      {(transcription || textInput) && medicalFiles.length === 0 && (
        <RecommendationBox>
          <strong>{t.recommendation_title}</strong>
          <p>{t.recommendation_text}</p>
        </RecommendationBox>
      )}

      <DiagnosisButton
        onClick={handleSubmit}
        disabled={isGeneratingDiagnosis || isTranscribing || (!transcription && !textInput)}
        $ready={(transcription || textInput) && !isGeneratingDiagnosis}
      >
        {isGeneratingDiagnosis ? (
          <>
            <Spinner />
            Processing...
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
