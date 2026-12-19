import { FaUserMd, FaStethoscope, FaCopy, FaDownload } from 'react-icons/fa'
import { Panel, PanelContent, PanelHeader } from '../../components/layout.styles.js'
import { ActionButton, ActionButtons, AudioLabel, AudioSection, CheckItem, CheckList, ConversationArea, DoctorMessage, ErrorMessage, LoadingMessage, MessageCard, MessageContent, MessageHeader, ResetButton, Spinner, Timestamp, WelcomeScreen } from './styles.js'
import { UrgencyBannerView } from './UrgencyBannerView.jsx'
import { FairnessMetrics } from './FairnessMetrics.jsx'
import { AudioPlayer } from './AudioPlayer.jsx'
import { ReasonList } from './ReasonList.jsx'
import { copyToClipboard } from '../../lib/clipboard.js'
import { FastPathBanner } from '../emergency/FastPathBanner.jsx'

export function ResultPanel({ conversation, downloadAudio, fairnessMetrics, fastPath, fileCount, pendingReports = 0, recordedAudio, resetConsultation, t, theme, urgencyLevel }) {
  return (
    <Panel>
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
              🔒 No data leaves this device<br/>
              🌐 EN | हिंदी | मराठी<br/>
              📡 Fully Offline — Gemma 4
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
                      <UrgencyBannerView urgencyLevel={urgencyLevel} />
                    )}

                    {(message.fairnessMetrics || fairnessMetrics) && (
                      <FairnessMetrics fairnessMetrics={fairnessMetrics} message={message} />
                    )}

                    {message.partial && <ErrorMessage>{t.assessment_partial}</ErrorMessage>}

                    <ReasonList reasons={message.reasons} t={t} title={t.reasons_title} />

                    <MessageContent>{message.content}</MessageContent>

                    {message.audioUrl && (
                      <AudioSection>
                        <AudioLabel>🎵 {t.audio_title}</AudioLabel>
                        <AudioPlayer 
                          audioUrl={message.audioUrl} 
                          autoPlay={message.autoPlay}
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
            🔄 {t.reset_button}
          </ResetButton>
        )}
      </PanelContent>
    </Panel>
  );
}
