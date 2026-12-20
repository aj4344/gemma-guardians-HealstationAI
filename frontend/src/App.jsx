import { useCallback, useRef, useState } from 'react'
import { ThemeProvider } from 'styled-components'
import { FaUser } from 'react-icons/fa'
import FacilityRecommendations from './components/FacilityRecommendations'
import LocationPermission from './components/LocationPermission'
import AboutSection from './components/ui/AboutSection'
import AyushmanBharatCard from './components/ui/AyushmanBharatCard'
import DisclaimerModal from './components/ui/DisclaimerModal'
import { TRANSLATIONS } from './i18n/translations.js'
import { darkTheme, lightTheme } from './theme/themes.js'
import { useApiStatus } from './features/settings/useApiStatus.js'
import { useRecorder } from './features/intake/useRecorder.js'
import { useIntake } from './features/intake/useIntake.js'
import { useAttachments } from './features/attachments/useAttachments.js'
import { useCase } from './features/case/useCase.js'
import { useSession } from './features/auth/useSession.js'
import { AdminNotice, LockScreen, SessionBar, SignInScreen } from './features/auth/AuthScreens.jsx'
import { useIdleTimeout } from './features/case/useIdleTimeout.js'
import { EndVisitButton, IdleNotice } from './features/case/EndVisit.jsx'
import { ExportData } from './features/case/ExportData.jsx'
import { ReferralSlip } from './features/case/ReferralSlip.jsx'
import { FollowUps } from './features/case/FollowUps.jsx'
import { FollowUpSetter } from './features/case/FollowUpSetter.jsx'
import { FastPathBanner } from './features/emergency/FastPathBanner.jsx'
import { useDoctorSearch } from './features/case/useDoctorSearch.js'
import { useConsultation } from './features/assessment/useConsultation.js'
import { useDeviceVoice } from './features/assessment/useDeviceVoice.js'
import { LanguageSelectScreen } from './features/settings/LanguageSelectScreen.jsx'
import { GlobalStyle } from './theme/GlobalStyle.js'
import { AppContainer, Footer, MainContent, Panel, PanelContent, PanelHeader } from './components/layout.styles.js'
import { AppHeader } from './features/settings/AppHeader.jsx'
import { VoiceInput } from './features/intake/VoiceInput.jsx'
import { TextInput } from './features/intake/TextInput.jsx'
import { FileUpload } from './features/attachments/FileUpload.jsx'
import { ScanViewer } from './features/imaging/ScanViewer.jsx'
import { useAssist } from './features/imaging/useAssist.js'
import { SubmitSection } from './features/assessment/SubmitSection.jsx'
import { useConsent } from './features/consent/useConsent.js'
import { ResultPanel } from './features/assessment/ResultPanel.jsx'
import { FindDoctorsButton, FindDoctorsButtonContainer, FindDoctorsDescription } from './features/case/styles.js'
import { DiagnosisLoading } from './features/assessment/DiagnosisLoading.jsx'

const IDLE_TIMEOUT_MS = 15 * 60 * 1000;

function App() {
  // Settings
  const [isDarkMode, setIsDarkMode] = useState(false);
  const [language, setLanguage] = useState('');
  const [showLanguageSelector, setShowLanguageSelector] = useState(true);
  const [showDisclaimer, setShowDisclaimer] = useState(false);
  const [showAboutSection, setShowAboutSection] = useState(false);
  const [showAyushmanCard, setShowAyushmanCard] = useState(false);
  const [idleCleared, setIdleCleared] = useState(null); // null | 'erased' | 'kept'

  const t = TRANSLATIONS[language] || TRANSLATIONS['en'];
  const theme = isDarkMode ? darkTheme : lightTheme;

  // Who is using the screen. When a hub session ends, the visit on screen is cleared before anyone else signs in.
  const sessionEnded = useRef(() => {});
  const session = useSession({ language, t, onEnded: () => sessionEnded.current() });

  // Each hook owns one part of the visit's state. The visit's case lives on the server and is erased with it.
  const { apiStatus, sttHealth, modelState, isOnline } = useApiStatus(language, session.status === 'ready');
  const { caseId, ensureCase, currentCaseId, endVisit, keepForFollowUp } = useCase(language, t.network_error);
  const [hasFollowUp, setHasFollowUp] = useState(false);
  const [followUpsKey, setFollowUpsKey] = useState(0);
  const recorder = useRecorder({ language, t, ensureCase });
  const consent = useConsent({ language, t, enabled: session.status === 'ready' });
  const deviceVoice = useDeviceVoice(language);
  const { textInput, setTextInput, vitalSigns, setVitalSigns, reset: resetIntake } = useIntake();
  const files = useAttachments({ language, t, ensureCase, currentCaseId });
  const assist = useAssist({ caseId, readyKey: files.readyKey, language });
  const {
    showLocationPrompt,
    userLocation,
    showDoctorRecommendations,
    showFindDoctorsButton,
    setShowFindDoctorsButton,
    handleLocationGranted,
    handleLocationDenied,
    handleFindDoctors,
    reset: resetDoctorSearch,
  } = useDoctorSearch();
  const onAssessed = useCallback(() => setShowFindDoctorsButton(true), [setShowFindDoctorsButton]);
  const {
    conversation,
    isGeneratingDiagnosis,
    loadingStage,
    loadingMessage,
    specialistRecommendation,
    urgencyLevel,
    fairnessMetrics,
    fastPath,
    pendingReports,
    emergencyException,
    handleSubmit,
    downloadAudio,
    reset: resetConversation,
  } = useConsultation({
    language,
    voice: deviceVoice,
    t,
    transcription: recorder.transcription,
    textInput,
    vitalSigns,
    ensureCase,
    consent,
    onAssessed,
  });

  // Language Selection
  const handleLanguageSelect = (selectedLang) => {
    setLanguage(selectedLang);
    setShowLanguageSelector(false);
    setShowDisclaimer(true); // Show disclaimer after language selection
  };
  
  // Disclaimer Acceptance
  const handleDisclaimerAccept = () => {
    setShowDisclaimer(false);
  };

  // End the visit: everything about this patient leaves the screen and the server. Used by the "End visit &
  // erase" button, by "start a new consultation", and after a period of inactivity (PRIV-03, PRIV-07).
  // `options.erase`: true always erases, false keeps the record; by default the record is kept only when a follow-up
  // day was set (CASE-04).
  const resetConsultation = (options) => {
    resetConversation();
    recorder.reset();
    resetIntake();
    consent.reset();
    files.reset();
    resetDoctorSearch();
    setHasFollowUp(false);
    return endVisit(options).then(() => setFollowUpsKey((key) => key + 1));
  };
  const eraseVisit = () => resetConsultation({ erase: true });
  const keepVisit = () => resetConsultation({ erase: false });
  sessionEnded.current = resetConsultation;

  // Signing out erases the visit first, while the server still knows who is asking.
  const handleSignOut = async () => {
    await resetConsultation();
    await session.signOut();
  };

  const hasVisitData = Boolean(
    caseId || textInput || vitalSigns || recorder.transcription || files.items.length || conversation.length
  );
  useIdleTimeout({
    enabled: hasVisitData,
    ms: IDLE_TIMEOUT_MS,
    onIdle: () => {
      resetConsultation();
      setIdleCleared(hasFollowUp ? 'kept' : 'erased');
    },
  });

  // After the PIN lock's idle period the device locks itself; a visit in progress stays behind the lock screen.
  useIdleTimeout({
    enabled: session.status === 'ready' && session.pinLock,
    ms: session.idleSeconds * 1000,
    onIdle: session.lock,
  });

  // Language Selection Screen
  if (showLanguageSelector) {
    return <LanguageSelectScreen handleLanguageSelect={handleLanguageSelect} language={language} theme={theme} />;
  }

  if (session.status === 'loading') return null;
  if (session.status === 'signin') {
    return <SignInScreen t={t} theme={theme} onSubmit={session.signIn} busy={session.busy} failure={session.failure} expired={session.expired} />;
  }
  if (session.status === 'admin') {
    return <AdminNotice t={t} theme={theme} user={session.user} onSignOut={session.signOut} />;
  }

  // Main App
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      {session.status === 'locked' && <LockScreen t={t} theme={theme} onSubmit={session.unlock} busy={session.busy} failure={session.failure} />}
      <AppContainer inert={session.status === 'locked' || undefined} aria-hidden={session.status === 'locked' || undefined}>
        <SessionBar t={t} user={session.user} pinLock={session.pinLock} onSignOut={handleSignOut} onLock={session.lock} />
        {idleCleared && <IdleNotice kept={idleCleared === 'kept'} onDismiss={() => setIdleCleared(null)} t={t} />}
        <AppHeader apiStatus={apiStatus} isDarkMode={isDarkMode} isOnline={isOnline} language={language} setIsDarkMode={setIsDarkMode} setLanguage={setLanguage} setShowAboutSection={setShowAboutSection} setShowAyushmanCard={setShowAyushmanCard} sttHealth={sttHealth} modelState={modelState} t={t} />

        <MainContent>
          <Panel>
            <PanelHeader>
              <FaUser size={24} />
              <div>
                <h2>{t.patient_panel}</h2>
                <p>{t.patient_desc}</p>
              </div>
            </PanelHeader>

            <PanelContent>
              {!hasVisitData && <FollowUps language={language} refreshKey={followUpsKey} t={t} />}
              <VoiceInput
                clearRecording={recorder.reset}
                confirmTranscription={recorder.confirmTranscription}
                confirmed={recorder.confirmed}
                downloadTranscription={recorder.downloadTranscription}
                editTranscription={recorder.editTranscription}
                fastPath={recorder.fastPath}
                isGeneratingDiagnosis={isGeneratingDiagnosis}
                isRecording={recorder.isRecording}
                isTranscribing={recorder.isTranscribing}
                quality={recorder.quality}
                recordedAudio={recorder.recordedAudio}
                t={t}
                textInput={textInput}
                theme={theme}
                toggleRecording={recorder.toggleRecording}
                transcription={recorder.transcription}
              />
              <TextInput isGeneratingDiagnosis={isGeneratingDiagnosis} setTextInput={setTextInput} setVitalSigns={setVitalSigns} t={t} textInput={textInput} theme={theme} vitalSigns={vitalSigns} />
              <FileUpload addFiles={files.addFiles} assist={assist} items={files.items} readyCount={files.readyCount} removeItem={files.removeItem} retryItem={files.retryItem} t={t} theme={theme} />
              <ScanViewer assist={assist} caseId={caseId} language={language} scanKey={files.scanKey} t={t} />
              <SubmitSection confirmed={recorder.confirmed} consent={consent} emergencyException={emergencyException} handleSubmit={handleSubmit} hasFiles={files.items.length > 0} isGeneratingDiagnosis={isGeneratingDiagnosis} isTranscribing={recorder.isTranscribing} t={t} textInput={textInput} transcription={recorder.transcription} />
              {conversation.length > 0 && <ReferralSlip caseId={caseId} language={language} t={t} />}
              {hasVisitData && <ExportData caseId={caseId} language={language} t={t} />}
              {conversation.length > 0 && <FollowUpSetter caseId={caseId} language={language} onChange={(has) => { setHasFollowUp(has); keepForFollowUp(has); }} t={t} />}
              {hasVisitData && <EndVisitButton onClick={eraseVisit} onKeep={hasFollowUp ? keepVisit : undefined} t={t} />}
            </PanelContent>
          </Panel>

          <ResultPanel caseId={caseId} conversation={conversation} downloadAudio={downloadAudio} fairnessMetrics={fairnessMetrics} fastPath={isGeneratingDiagnosis ? null : fastPath} fileCount={files.items.length} language={language} pendingReports={pendingReports} recordedAudio={recorder.recordedAudio} resetConsultation={resetConsultation} t={t} theme={theme} urgencyLevel={urgencyLevel} />
        </MainContent>

        <Footer>
          <p>© {new Date().getFullYear()} HealStation AI. {t.disclaimer}</p>
        </Footer>

        {showFindDoctorsButton && (
          <FindDoctorsButtonContainer>
            <FindDoctorsButton onClick={handleFindDoctors}>
              {t.find_facilities_button}
            </FindDoctorsButton>
            <FindDoctorsDescription>
              {t.find_facilities_desc}
            </FindDoctorsDescription>
          </FindDoctorsButtonContainer>
        )}

        {showDoctorRecommendations && specialistRecommendation && userLocation && (
          <FacilityRecommendations
            userLocation={userLocation}
            recommendedSpecialty={specialistRecommendation}
            language={language}
          />
        )}

        {isGeneratingDiagnosis && (
          <DiagnosisLoading
            stage={loadingStage}
            message={loadingMessage}
            banner={<FastPathBanner fastPath={fastPath} t={t} waiting />}
            t={t}
          />
        )}

        {showLocationPrompt && (
          <LocationPermission
            onLocationGranted={(location) => handleLocationGranted(location, handleSubmit)}
            onLocationDenied={() => handleLocationDenied(handleSubmit)}
            language={language}
          />
        )}

        {showAboutSection && (
          <AboutSection onClose={() => setShowAboutSection(false)} t={t} />
        )}

        {showAyushmanCard && (
          <AyushmanBharatCard 
            onClose={() => setShowAyushmanCard(false)}
            language={language}
            translations={t}
          />
        )}

        {showDisclaimer && (
          <DisclaimerModal
            onAccept={handleDisclaimerAccept}
            language={language}
          />
        )}
      </AppContainer>
    </ThemeProvider>
  );
}

export default App
