import { useState } from 'react'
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
import { useFileSelection } from './features/attachments/useFileSelection.js'
import { useDoctorSearch } from './features/case/useDoctorSearch.js'
import { useConsultation } from './features/assessment/useConsultation.js'
import { LanguageSelectScreen } from './features/settings/LanguageSelectScreen.jsx'
import { GlobalStyle } from './theme/GlobalStyle.js'
import { AppContainer, Footer, MainContent, Panel, PanelContent, PanelHeader } from './components/layout.styles.js'
import { AppHeader } from './features/settings/AppHeader.jsx'
import { VoiceInput } from './features/intake/VoiceInput.jsx'
import { TextInput } from './features/intake/TextInput.jsx'
import { FileUpload } from './features/attachments/FileUpload.jsx'
import { SubmitSection } from './features/assessment/SubmitSection.jsx'
import { ResultPanel } from './features/assessment/ResultPanel.jsx'
import { FindDoctorsButton, FindDoctorsButtonContainer, FindDoctorsDescription } from './features/case/styles.js'
import { DiagnosisLoading } from './features/assessment/DiagnosisLoading.jsx'

function App() {
  // Settings
  const [isDarkMode, setIsDarkMode] = useState(false);
  const [language, setLanguage] = useState('');
  const [showLanguageSelector, setShowLanguageSelector] = useState(true);
  const [showDisclaimer, setShowDisclaimer] = useState(false);
  const [showAboutSection, setShowAboutSection] = useState(false);
  const [showAyushmanCard, setShowAyushmanCard] = useState(false);

  const t = TRANSLATIONS[language] || TRANSLATIONS['en'];
  const theme = isDarkMode ? darkTheme : lightTheme;

  // Each hook owns one part of the visit's state
  const { apiStatus, sttHealth, isOnline, computeMode, setComputeMode } = useApiStatus(language);
  const { isRecording, recordedAudio, transcription, isTranscribing, toggleRecording, downloadTranscription, reset: resetRecording } = useRecorder(language);
  const { textInput, setTextInput, vitalSigns, setVitalSigns, reset: resetIntake } = useIntake();
  const { medicalFiles, filePreviews, handleFileUpload, removeFile, reset: resetFiles } = useFileSelection(t);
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
  const {
    conversation,
    isGeneratingDiagnosis,
    loadingStage,
    loadingMessage,
    specialistRecommendation,
    urgencyLevel,
    fairnessMetrics,
    handleSubmit,
    downloadAudio,
    reset: resetConversation,
  } = useConsultation({
    language,
    computeMode,
    transcription,
    textInput,
    vitalSigns,
    medicalFiles,
    onAssessed: () => setShowFindDoctorsButton(true),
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

  // Reset Everything (but preserve location)
  const resetConsultation = () => {
    resetConversation();
    resetRecording();
    resetIntake();
    resetFiles();
    resetDoctorSearch();
  };

  // Language Selection Screen
  if (showLanguageSelector) {
    return <LanguageSelectScreen handleLanguageSelect={handleLanguageSelect} language={language} theme={theme} />;
  }

  // Main App
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <AppContainer>
        <AppHeader apiStatus={apiStatus} computeMode={computeMode} isDarkMode={isDarkMode} isOnline={isOnline} language={language} setComputeMode={setComputeMode} setIsDarkMode={setIsDarkMode} setLanguage={setLanguage} setShowAboutSection={setShowAboutSection} setShowAyushmanCard={setShowAyushmanCard} sttHealth={sttHealth} t={t} />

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
              <VoiceInput downloadTranscription={downloadTranscription} isGeneratingDiagnosis={isGeneratingDiagnosis} isRecording={isRecording} isTranscribing={isTranscribing} recordedAudio={recordedAudio} resetConsultation={resetConsultation} t={t} textInput={textInput} theme={theme} toggleRecording={toggleRecording} transcription={transcription} />
              <TextInput isGeneratingDiagnosis={isGeneratingDiagnosis} setTextInput={setTextInput} setVitalSigns={setVitalSigns} t={t} textInput={textInput} theme={theme} vitalSigns={vitalSigns} />
              <FileUpload filePreviews={filePreviews} handleFileUpload={handleFileUpload} medicalFiles={medicalFiles} removeFile={removeFile} t={t} theme={theme} />
              <SubmitSection handleSubmit={handleSubmit} isGeneratingDiagnosis={isGeneratingDiagnosis} isTranscribing={isTranscribing} medicalFiles={medicalFiles} t={t} textInput={textInput} transcription={transcription} />
            </PanelContent>
          </Panel>

          <ResultPanel conversation={conversation} downloadAudio={downloadAudio} fairnessMetrics={fairnessMetrics} medicalFiles={medicalFiles} recordedAudio={recordedAudio} resetConsultation={resetConsultation} t={t} theme={theme} urgencyLevel={urgencyLevel} />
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
