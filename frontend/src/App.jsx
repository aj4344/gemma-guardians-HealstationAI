import { useCallback, useState } from 'react'
import { ThemeProvider } from 'styled-components'
import { FaUser } from 'react-icons/fa'
import DoctorRecommendations from './components/DoctorRecommendations'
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
import { useIdleTimeout } from './features/case/useIdleTimeout.js'
import { EndVisitButton, IdleNotice } from './features/case/EndVisit.jsx'
import { FastPathBanner } from './features/emergency/FastPathBanner.jsx'
import { useDoctorSearch } from './features/case/useDoctorSearch.js'
import { useConsultation } from './features/assessment/useConsultation.js'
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
  const [idleCleared, setIdleCleared] = useState(false);

  const t = TRANSLATIONS[language] || TRANSLATIONS['en'];
  const theme = isDarkMode ? darkTheme : lightTheme;

  // Each hook owns one part of the visit's state. The visit's case lives on the server and is erased with it.
  const { apiStatus, sttHealth, modelState, isOnline } = useApiStatus(language);
  const { caseId, ensureCase, currentCaseId, endVisit } = useCase(language, t.network_error);
  const recorder = useRecorder({ language, t, ensureCase });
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
    handleSubmit,
    downloadAudio,
    reset: resetConversation,
  } = useConsultation({
    language,
    t,
    transcription: recorder.transcription,
    textInput,
    vitalSigns,
    ensureCase,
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
  const resetConsultation = () => {
    resetConversation();
    recorder.reset();
    resetIntake();
    files.reset();
    resetDoctorSearch();
    endVisit();
  };

  const hasVisitData = Boolean(
    caseId || textInput || vitalSigns || recorder.transcription || files.items.length || conversation.length
  );
  useIdleTimeout({
    enabled: hasVisitData,
    ms: IDLE_TIMEOUT_MS,
    onIdle: () => {
      resetConsultation();
      setIdleCleared(true);
    },
  });

  // Language Selection Screen
  if (showLanguageSelector) {
    return <LanguageSelectScreen handleLanguageSelect={handleLanguageSelect} language={language} theme={theme} />;
  }

  // Main App
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <AppContainer>
        {idleCleared && <IdleNotice onDismiss={() => setIdleCleared(false)} t={t} />}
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
              <SubmitSection confirmed={recorder.confirmed} handleSubmit={handleSubmit} hasFiles={files.items.length > 0} isGeneratingDiagnosis={isGeneratingDiagnosis} isTranscribing={recorder.isTranscribing} t={t} textInput={textInput} transcription={recorder.transcription} />
              {hasVisitData && <EndVisitButton onClick={resetConsultation} t={t} />}
            </PanelContent>
          </Panel>

          <ResultPanel conversation={conversation} downloadAudio={downloadAudio} fairnessMetrics={fairnessMetrics} fastPath={isGeneratingDiagnosis ? null : fastPath} fileCount={files.items.length} pendingReports={pendingReports} recordedAudio={recorder.recordedAudio} resetConsultation={resetConsultation} t={t} theme={theme} urgencyLevel={urgencyLevel} />
        </MainContent>

        <Footer>
          <p>© {new Date().getFullYear()} HealStation AI. {t.disclaimer}</p>
        </Footer>

        {showFindDoctorsButton && (
          <FindDoctorsButtonContainer>
            <FindDoctorsButton onClick={handleFindDoctors}>
              {t.find_doctors_button}
            </FindDoctorsButton>
            <FindDoctorsDescription>
              {t.find_doctors_desc}
            </FindDoctorsDescription>
          </FindDoctorsButtonContainer>
        )}

        {showDoctorRecommendations && specialistRecommendation && userLocation && (
          <DoctorRecommendations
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
          <AboutSection onClose={() => setShowAboutSection(false)} />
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
