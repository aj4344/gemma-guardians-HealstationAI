import { FaStop, FaMicrophone, FaTrash, FaDownload } from 'react-icons/fa'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { ButtonGroup, RecordButton, RecordingArea, SmallButton, Status, TranscriptionBox } from './styles.js'

export function VoiceInput({ downloadTranscription, isGeneratingDiagnosis, isRecording, isTranscribing, recordedAudio, resetConsultation, t, textInput, theme, toggleRecording, transcription }) {
  return (
    <Section>
      <SectionTitle>{t.step1_title}</SectionTitle>
      <SectionDesc>{t.step1_desc}</SectionDesc>

      <RecordingArea>
        <RecordButton 
          onClick={toggleRecording}
          $recording={isRecording}
          disabled={isGeneratingDiagnosis || isTranscribing}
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

        {recordedAudio && (
          <ButtonGroup>
            <SmallButton onClick={resetConsultation}>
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
            <p>{transcription}</p>
          </TranscriptionBox>
        )}
      </RecordingArea>
    </Section>
  );
}
