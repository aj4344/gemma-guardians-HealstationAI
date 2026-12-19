import { FaStop, FaMicrophone, FaTrash, FaDownload, FaCheck } from 'react-icons/fa'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { FastPathBanner } from '../emergency/FastPathBanner.jsx'
import { ButtonGroup, RecordButton, RecordingArea, SmallButton, Status, TranscriptEditor, TranscriptNotice, TranscriptionBox } from './styles.js'

const LANGUAGE_NAMES = { en: 'English', hi: 'हिंदी', mr: 'मराठी' }

export function VoiceInput({
  clearRecording,
  confirmTranscription,
  downloadTranscription,
  editTranscription,
  fastPath,
  isGeneratingDiagnosis,
  isRecording,
  isTranscribing,
  quality,
  confirmed,
  recordedAudio,
  t,
  textInput,
  theme,
  toggleRecording,
  transcription,
}) {
  return (
    <Section>
      <SectionTitle>{t.step1_title}</SectionTitle>
      <SectionDesc>{t.step1_desc}</SectionDesc>

      <RecordingArea>
        <RecordButton 
          onClick={toggleRecording}
          $recording={isRecording}
          disabled={isGeneratingDiagnosis || isTranscribing}
          aria-label={t.step1_title}
        >
          {isRecording ? <FaStop size={24} /> : <FaMicrophone size={24} />}
        </RecordButton>

        <Status>
          {isTranscribing ? (
            <span style={{color: theme.primary}}>🔄 {t.transcribing_audio}</span>
          ) : recordedAudio ? (
            <span style={{color: theme.success}}>✅ {t.audio_recorded}</span>
          ) : textInput ? (
            <span style={{color: theme.success}}>✅ Text input provided</span>
          ) : (
            <span style={{color: theme.error}}>🎤 {t.text_required}</span>
          )}
        </Status>

        {/* Danger signs found in what was said show at once, before the text is confirmed (AUD-05). */}
        <FastPathBanner fastPath={fastPath} t={t} />

        {recordedAudio && (
          <ButtonGroup>
            <SmallButton onClick={clearRecording}>
              <FaTrash /> {t.clear_recording}
            </SmallButton>
            {transcription && (
              <SmallButton onClick={downloadTranscription}>
                <FaDownload /> {t.download_transcription}
              </SmallButton>
            )}
          </ButtonGroup>
        )}

        {transcription && (
          <TranscriptionBox>
            <strong>{t.transcription_label}</strong>
            <TranscriptEditor
              value={transcription}
              onChange={(event) => editTranscription(event.target.value)}
              aria-label={t.transcription_label}
              disabled={isGeneratingDiagnosis}
            />
            <small>{t.transcript_edit_hint}</small>
            {quality?.lowConfidence && <TranscriptNotice>{t.transcript_low_confidence}</TranscriptNotice>}
            {quality?.languageMismatch && (
              <TranscriptNotice>
                {t.transcript_language_mismatch.replace('{detected}', LANGUAGE_NAMES[quality.detectedLanguage] || quality.detectedLanguage || '?')}
              </TranscriptNotice>
            )}
            {!confirmed && (
              <ButtonGroup>
                <SmallButton onClick={confirmTranscription}>
                  <FaCheck /> {t.transcript_confirm}
                </SmallButton>
              </ButtonGroup>
            )}
          </TranscriptionBox>
        )}
      </RecordingArea>
    </Section>
  );
}
