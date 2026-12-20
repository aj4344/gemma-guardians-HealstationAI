import { FaUserMd, FaStethoscope, FaCopy, FaDownload } from 'react-icons/fa'
import { Panel, PanelContent, PanelHeader } from '../../components/layout.styles.js'
import { ActionButton, ActionButtons, AudioLabel, AudioSection, CheckItem, CheckList, ConversationArea, DoctorMessage, ErrorMessage, LoadingMessage, MessageCard, MessageContent, MessageHeader, ResetButton, Spinner, Timestamp, WelcomeScreen } from './styles.js'
import { UrgencyBannerView } from './UrgencyBannerView.jsx'
import { FairnessMetrics } from './FairnessMetrics.jsx'
import { AudioPlayer } from './AudioPlayer.jsx'
import { SpokenReply } from './SpokenReply.jsx'
import { ReasonList } from './ReasonList.jsx'
import { ProblemReport } from './ProblemReport.jsx'
import { ActionList, CallEmergency, ConflictNotice, LabTable } from './ResultDetails.jsx'
import { copyToClipboard } from '../../lib/clipboard.js'
import { FastPathBanner } from '../emergency/FastPathBanner.jsx'
import { FirstAid } from '../emergency/FirstAid.jsx'

export function ResultPanel({ caseId, conversation, downloadAudio, fairnessMetrics, fastPath, fileCount, language, pendingReports = 0, recordedAudio, resetConsultation, t, theme, urgencyLevel }) {
  return (
    <Panel data-testid="result-panel">
      <PanelHeader>
        <FaUserMd size={24} />
        <div>
          <h2>{t.doctor_panel}</h2>
          <p>{t.doctor_desc}</p>
        </div>
      </PanelHeader>

      <PanelContent>
        {/* What the safety rules found stays on screen, whatever happens to the full assessment (INV-1). */}
        <FastPathBanner fastPath={fastPath} t={t} />
        <FirstAid caseId={caseId} language={language} t={t} urgencyLevel={urgencyLevel} />
        {pendingReports > 0 && <ErrorMessage data-testid="pending-reports">{t.pending_reports_notice}</ErrorMessage>}

        {conversation.length === 0 ? (
          <WelcomeScreen>
            <FaStethoscope size={64} />
            <h1>{t.header}</h1>
            <div style={{
              background: 'rgba(99,179,237,0.08)',
              border: '1px solid rgba(99,179,237,0.25)',
              borderRadius: '12px',
              padding: '0.85rem 1.25rem',
              margin: '0.75rem 0 1rem',
              textAlign: 'left',
              lineHeight: '2',
              fontSize: '0.88rem',
              letterSpacing: '0.01em',
            }}>
              {t.welcome_no_data}<br/>
              🌐 EN | हिंदी | मराठी<br/>
              {t.welcome_offline}
            </div>
            <CheckList>
              <CheckItem style={{color: recordedAudio ? theme.success : theme.error}}>
                {recordedAudio ? '✅' : '⏳'} {t.record_required}
              </CheckItem>
              <CheckItem style={{color: fileCount > 0 ? theme.success : theme.error}}>
                {fileCount > 0 ? '✅' : '⏳'} {t.files_required}
              </CheckItem>
            </CheckList>
          </WelcomeScreen>
        ) : (
          <ConversationArea>
            {conversation.map((message, index) => (
              <MessageCard key={index}>
                {message.type === 'doctor' && (
                  <DoctorMessage>
                    <MessageHeader>
                      <FaUserMd />
                      <h4>{t.analysis_title}</h4>
                      <Timestamp>{message.timestamp}</Timestamp>
                    </MessageHeader>

                    {/* Urgency Banner */}
                    {urgencyLevel && (
                      <UrgencyBannerView urgencyLevel={urgencyLevel} t={t} />
                    )}

                    {(message.fairnessMetrics || fairnessMetrics) && (
                      <FairnessMetrics fairnessMetrics={fairnessMetrics} message={message} t={t} />
                    )}

                    {message.partial && <ErrorMessage>{t.assessment_partial}</ErrorMessage>}
                    {message.modelUnavailable && <ErrorMessage data-testid="model-offline">{t.model_offline_notice}</ErrorMessage>}

                    <ReasonList reasons={message.reasons} t={t} title={t.reasons_title} />
                    <ConflictNotice conflicts={message.conflicts} t={t} />

                    {fastPath?.urgency !== 'high' && <CallEmergency urgency={urgencyLevel} numbers={message.emergencyNumbers} t={t} />}
                    <ActionList actions={message.actions} t={t} />
                    <LabTable reports={message.labs} t={t} />

                    <MessageContent>{message.content}</MessageContent>

                    <ProblemReport caseId={caseId} assessmentId={message.assessmentId} symptoms={message.symptomsSent} language={language} t={t} />

                    {message.voice && (
                      <AudioSection>
                        <AudioLabel>🎵 {t.audio_title}</AudioLabel>
                        <SpokenReply text={message.content} voice={message.voice} autoPlay={message.autoPlay} t={t} />
                      </AudioSection>
                    )}

                    {message.audioUrl && (
                      <AudioSection>
                        <AudioLabel>🎵 {t.audio_title}</AudioLabel>
                        <AudioPlayer 
                          audioUrl={message.audioUrl} 
                          autoPlay={message.autoPlay}
                          t={t}
                        />
                      </AudioSection>
                    )}

                    <ActionButtons>
                      <ActionButton onClick={() => copyToClipboard(message.content)}>
                        <FaCopy /> {t.copy_text}
                      </ActionButton>
                      {message.audioUrl && (
                        <ActionButton onClick={() => downloadAudio(message.audioUrl, message.timestamp)}>
                          <FaDownload /> {t.download_audio}
                        </ActionButton>
                      )}
                    </ActionButtons>
                  </DoctorMessage>
                )}

                {message.type === 'loading' && (
                  <LoadingMessage>
                    <Spinner />
                    {message.content}
                  </LoadingMessage>
                )}

                {message.type === 'error' && (
                  <ErrorMessage>
                    ❌ {message.content}
                  </ErrorMessage>
                )}
              </MessageCard>
            ))}
          </ConversationArea>
        )}

        {conversation.length > 0 && (
          <ResetButton onClick={resetConsultation}>
            {t.reset_button}
          </ResetButton>
        )}
      </PanelContent>
    </Panel>
  );
}
