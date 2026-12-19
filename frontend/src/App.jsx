import { useState, useEffect } from 'react'
import axios from 'axios'
import { apiUrl } from './config'
import { ThemeProvider } from 'styled-components'
import { FaStethoscope, FaGlobe, FaInfoCircle, FaHeart, FaSun, FaMoon, FaUser, FaStop, FaMicrophone, FaTrash, FaDownload, FaCopy, FaUpload, FaFilePdf, FaHeartbeat, FaUserMd } from 'react-icons/fa'
import { EmergencyButton } from './components/ui/EmergencyButton'
import DoctorRecommendations from './components/DoctorRecommendations'
import LocationPermission from './components/LocationPermission'
import AboutSection from './components/ui/AboutSection'
import AyushmanBharatCard from './components/ui/AyushmanBharatCard'
import DisclaimerModal from './components/ui/DisclaimerModal'
import { TRANSLATIONS } from './i18n/translations.js'
import { darkTheme, lightTheme } from './theme/themes.js'
import { GlobalStyle } from './theme/GlobalStyle.js'
import { AboutButton, AyushmanButton, Disclaimer, Header, HeaderControls, LanguageButton, LanguageButtons, LanguageCard, LanguageScreen, LanguageSelect, LanguageTitle, Logo, StatusBadge, ThemeButton } from './features/settings/styles.js'
import { AppContainer, Footer, MainContent, Panel, PanelContent, PanelHeader, Section, SectionDesc, SectionTitle } from './components/layout.styles.js'
import { ButtonGroup, RecordButton, RecordingArea, SmallButton, Status, TextInputArea, TextInputBox, TranscriptionBox, VitalSignsInput } from './features/intake/styles.js'
import { FileCard, FileGrid, FileInfo, FileName, FilePreview, FileSize, RemoveButton, UploadArea, UploadZone } from './features/attachments/styles.js'
import { ActionButton, ActionButtons, AudioLabel, AudioSection, CheckItem, CheckList, ConversationArea, DiagnosisButton, DoctorMessage, ErrorMessage, FairnessBadge, FairnessHeaderRow, FairnessMeta, FairnessRow, FairnessWidget, LoadingMessage, MessageCard, MessageContent, MessageHeader, RecommendationBox, ResetButton, Spinner, Timestamp, UrgencyBanner, WelcomeScreen } from './features/assessment/styles.js'
import { AudioPlayer } from './features/assessment/AudioPlayer.jsx'
import { FindDoctorsButton, FindDoctorsButtonContainer, FindDoctorsDescription } from './features/case/styles.js'
import { DiagnosisLoading } from './features/assessment/DiagnosisLoading.jsx'

function App() {
  // Main State
  const [isDarkMode, setIsDarkMode] = useState(false);
  const [language, setLanguage] = useState('');
  const [showLanguageSelector, setShowLanguageSelector] = useState(true);
  const [showDisclaimer, setShowDisclaimer] = useState(false);
  const [conversation, setConversation] = useState([]);
  const [apiStatus, setApiStatus] = useState('checking');
  const [computeMode, setComputeMode] = useState('auto'); // 'auto' | 'offline' | 'online'
  const [sttHealth, setSttHealth] = useState(null);
  
  // New Loading States for Professional Animation
  const [isGeneratingDiagnosis, setIsGeneratingDiagnosis] = useState(false);
  const [loadingStage, setLoadingStage] = useState('analyzing');
  const [loadingMessage, setLoadingMessage] = useState('');
  
  // Audio States
  const [isRecording, setIsRecording] = useState(false);
  const [mediaRecorder, setMediaRecorder] = useState(null);
  const [recordedAudio, setRecordedAudio] = useState(null);
  const [transcription, setTranscription] = useState('');
  const [isTranscribing, setIsTranscribing] = useState(false);
  
  // Text Input States
  const [textInput, setTextInput] = useState('');
  const [vitalSigns, setVitalSigns] = useState('');
  
  // File States
  const [medicalFiles, setMedicalFiles] = useState([]);
  const [filePreviews, setFilePreviews] = useState([]);

  // Location States
  const [showLocationPrompt, setShowLocationPrompt] = useState(false);
  const [userLocation, setUserLocation] = useState(null);
  const [locationPermissionGranted, setLocationPermissionGranted] = useState(false);
  
  // Doctor Recommendation States
  const [specialistRecommendation, setSpecialistRecommendation] = useState(null);
  const [urgencyLevel, setUrgencyLevel] = useState(null);
  const [fairnessMetrics, setFairnessMetrics] = useState(null);
  const [showDoctorRecommendations, setShowDoctorRecommendations] = useState(false);
  const [showFindDoctorsButton, setShowFindDoctorsButton] = useState(false);
  
  // Modal States
  const [showAboutSection, setShowAboutSection] = useState(false);
  const [showAyushmanCard, setShowAyushmanCard] = useState(false);

  const t = TRANSLATIONS[language] || TRANSLATIONS['en'];
  const theme = isDarkMode ? darkTheme : lightTheme;

  const [isOnline, setIsOnline] = useState(navigator.onLine);
  useEffect(() => {
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  // Compute Mode Auto Toggle
  useEffect(() => {
    if (computeMode === 'auto' && !isOnline) {
      setComputeMode('offline');
    }
  }, [isOnline, computeMode]);

  // API Connection Check: poll until the backend answers; one loop per
  // language selection, cancelled when the language changes or on unmount.
  useEffect(() => {
    if (!language) return undefined;
    let cancelled = false;
    let retryTimer = null;

    const checkSttHealth = async () => {
      try {
        const response = await axios.get(apiUrl('/api/stt-health'), { timeout: 30000 });
        if (!cancelled) setSttHealth(response.data);
      } catch (error) {
        console.error('STT health check failed:', error);
        if (!cancelled) setSttHealth({ ready: false, error: error.message });
      }
    };

    const checkApiConnection = async () => {
      try {
        const response = await axios.get(apiUrl('/api'), { timeout: 10000 });
        if (!cancelled && response.status === 200) {
          setApiStatus('connected');
          checkSttHealth();
        }
      } catch (error) {
        if (cancelled) return;
        console.error('API connection failed:', error);
        setApiStatus('error');
        retryTimer = setTimeout(checkApiConnection, 5000);
      }
    };

    checkApiConnection();
    return () => {
      cancelled = true;
      clearTimeout(retryTimer);
    };
  }, [language]);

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

  // Audio Recording
  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      
      recorder.onstop = async () => {
        const audioBlob = new Blob(chunks, { type: 'audio/webm' });
        setRecordedAudio(audioBlob);
        stream.getTracks().forEach(track => track.stop());
        await transcribeAudio(audioBlob);
      };
      
      recorder.start();
      setMediaRecorder(recorder);
      setIsRecording(true);
    } catch (error) {
      console.error('Recording failed:', error);
      const permissionMessages = {
        en: 'Could not access microphone. Please grant permission.',
        hi: 'माइक्रोफोन एक्सेस नहीं हो सका। कृपया अनुमति दें।',
        mr: 'मायक्रोफोन वापरता आला नाही. कृपया परवानगी द्या.',
      };
      alert(permissionMessages[language] || permissionMessages.en);
    }
  };

  const stopRecording = () => {
    if (mediaRecorder && mediaRecorder.state === 'recording') {
      mediaRecorder.stop();
      setIsRecording(false);
    }
  };

  const toggleRecording = () => {
    if (isRecording) {
      stopRecording();
    } else {
      startRecording();
    }
  };

  // Audio Transcription
  const transcribeAudio = async (audioBlob) => {
    setIsTranscribing(true);
    try {
      const formData = new FormData();
      const webmFile = new File([audioBlob], 'recording.webm', { type: 'audio/webm' });
      formData.append('audio', webmFile);
      formData.append('language', language);

      const response = await axios.post(apiUrl('/api/transcribe-audio'), formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });

      setTranscription(response.data.text);
    } catch (error) {
      console.error('Transcription failed:', error);
      const detail = error.response?.data?.detail;
      alert(typeof detail === 'string' ? detail : 'Failed to transcribe audio. Please try again.');
      setRecordedAudio(null);
    } finally {
      setIsTranscribing(false);
    }
  };

  // File Upload
  const handleFileUpload = (e) => {
    const files = Array.from(e.target.files);
    const maxFiles = 8;
    
    if (medicalFiles.length + files.length > maxFiles) {
      alert(t.max_files_reached);
      return;
    }
    
    const validFiles = files.filter(file => {
      return file.type.startsWith('image/') || file.type === 'application/pdf';
    });
    
    if (validFiles.length !== files.length) {
      alert('Please select only image files (JPG, PNG) or PDF files.');
      return;
    }
    
    setMedicalFiles(prev => [...prev, ...validFiles]);
    
    // Generate previews
    validFiles.forEach((file) => {
      if (file.type.startsWith('image/')) {
        const reader = new FileReader();
        reader.onload = () => {
          setFilePreviews(prev => [...prev, {
            type: 'image',
            name: file.name,
            url: reader.result,
            size: (file.size / 1024 / 1024).toFixed(2) + ' MB'
          }]);
        };
        reader.readAsDataURL(file);
      } else {
        setFilePreviews(prev => [...prev, {
          type: 'pdf',
          name: file.name,
          size: (file.size / 1024 / 1024).toFixed(2) + ' MB'
        }]);
      }
    });
  };

  const removeFile = (index) => {
    setMedicalFiles(prev => prev.filter((_, i) => i !== index));
    setFilePreviews(prev => prev.filter((_, i) => i !== index));
  };

  // Submit Consultation
  // Poll for audio file readiness (optimized for speed)
  const pollAudioStatus = async (filename, maxAttempts = 20) => {
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      try {
        const response = await axios.get(apiUrl(`/api/audio-status/${filename}`));
        
        if (response.data.ready) {
          console.log(`🎵 Audio ready after ${attempt + 1} attempts, size: ${response.data.file_size} bytes`);
          return true;
        }
        
        console.log(`🎵 Audio not ready, attempt ${attempt + 1}/${maxAttempts}, status: ${response.data.status}`);
        
        // Faster polling - shorter wait times
        const waitTime = attempt < 5 ? 500 : 800; // Start with 500ms, then 800ms
        await new Promise(resolve => setTimeout(resolve, waitTime));
      } catch (error) {
        console.log(`🎵 Audio status check failed, attempt ${attempt + 1}:`, error.message);
        await new Promise(resolve => setTimeout(resolve, 500));
      }
    }
    
    console.log('🎵 Audio polling timeout - proceeding anyway');
    return false;
  };

  const handleSubmit = async () => {
    // Check if we have either audio transcription or text input
    let patientText = transcription || textInput;
    if (!patientText) {
      return;
    }
    
    // Append vital signs if provided
    if (vitalSigns.trim()) {
      patientText += `\n\n[Vital Signs]: ${vitalSigns}`;
    }
    
    setIsGeneratingDiagnosis(true);
    setLoadingStage('analyzing');
    setLoadingMessage('Processing your symptoms and medical data...');
    
    try {
      // Stage 1: Analyzing
      setLoadingStage('analyzing');
      setLoadingMessage('AI Doctor is analyzing your symptoms and medical files...');
      
      // Process files
      const imageDataList = [];
      const pdfDataList = [];
      
      for (const file of medicalFiles) {
        const reader = new FileReader();
        const fileData = await new Promise((resolve) => {
          reader.onload = () => resolve(reader.result.split(',')[1]);
          reader.readAsDataURL(file);
        });
        
        if (file.type.startsWith('image/')) {
          imageDataList.push(fileData);
        } else if (file.type === 'application/pdf') {
          pdfDataList.push({ name: file.name, data: fileData });
        }
      }

      // Stage 2: Generating diagnosis
      setLoadingStage('generating');
      setLoadingMessage('Generating comprehensive medical diagnosis...');

      // Brief pause to show the stage change
      await new Promise(resolve => setTimeout(resolve, 200));

      // DEMO INTERCEPT: disabled — all queries now route to live Gemma4 backend
      // const demoHit = matchDemoQuery(patientText, language);
      // if (demoHit) { ... }

      // Send to API
      const response = await axios.post(apiUrl('/api/get-doctor-response'), {
        patient_text: patientText,
        typed_text: textInput || null,
        transcription_text: transcription || null,
        language: language,
        image_data: imageDataList,
        pdf_data: pdfDataList,
        image_count: imageDataList.length,
        pdf_count: pdfDataList.length,
        execution_mode: computeMode === 'auto' ? null : computeMode,
      }, {
        headers: { 'Content-Type': 'application/json' },
        timeout: 120000 // Increased timeout for longer generation
      });

      if (response.data?.doctor_response) {
        // Extract specialist recommendation and urgency level
        const specialistRec = response.data.specialist_recommendation || 'general';
        const urgency = response.data.urgency_level || 'low';
        const fairnessData = response.data.fairness_metrics || null;
        
        console.log('🔍 Raw API response specialist_recommendation:', response.data.specialist_recommendation);
        console.log('🔍 Processed specialistRec:', specialistRec);
        
        setSpecialistRecommendation(specialistRec);
        setUrgencyLevel(urgency);
        setFairnessMetrics(fairnessData);
        
        console.log('🩺 Specialist recommendation:', specialistRec);
        console.log('⚡ Urgency level:', urgency);
        
        // Stage 3: Waiting for audio
        setLoadingStage('audio');
        setLoadingMessage('Generating high-quality audio response...');
        
        let finalAudioUrl = null;
        
        if (response.data.audio_url) {
          // Extract filename from URL for polling
          const audioPath = response.data.audio_url.startsWith('/') 
            ? response.data.audio_url 
            : `/${response.data.audio_url}`;
          const filename = audioPath.split('/').pop();
          
          console.log('🎵 Starting audio polling for:', filename);
          
          // Wait for audio to be fully generated
          const audioReady = await pollAudioStatus(filename);
          
          if (audioReady) {
            finalAudioUrl = apiUrl(audioPath);
            console.log('🎵 Audio URL constructed:', finalAudioUrl);
          } else {
            console.log('⚠️ Audio polling timeout, but proceeding with URL');
            finalAudioUrl = apiUrl(audioPath);
          }
        } else {
          console.log('⚠️ No audio_url received from API');
        }

        // Stage 4: Finalizing
        setLoadingStage('finalizing');
        setLoadingMessage('Finalizing diagnosis presentation...');
        
        // Quick finalization
        await new Promise(resolve => setTimeout(resolve, 300));

        const doctorMessage = {
          type: 'doctor',
          content: response.data.doctor_response,
          timestamp: new Date().toLocaleTimeString(),
          audioUrl: finalAudioUrl,
          autoPlay: true,
          specialistRecommendation: specialistRec,
          urgencyLevel: urgency,
          fairnessMetrics: fairnessData
        };
        
        setConversation(prev => [...prev, doctorMessage]);
        
        // Show find doctors button if specialist recommended (including general practitioners)
        if (specialistRec && specialistRec.trim() !== '') {
          console.log('🔘 Setting showFindDoctorsButton to true for specialist:', specialistRec);
          setShowFindDoctorsButton(true);
        } else {
          console.log('🔘 Not showing find doctors button - no specialist recommendation');
        }
      }
      
    } catch (error) {
      console.error('Consultation error:', error);
      
      const errorMessage = {
        type: 'error',
        // The server sends a localized, patient-safe explanation in `detail`.
        content: typeof error.response?.data?.detail === 'string' ? error.response.data.detail : `Error: ${error.message}`,
        timestamp: new Date().toLocaleTimeString()
      };
      
      setConversation(prev => [...prev, errorMessage]);
    } finally {
      setIsGeneratingDiagnosis(false);
      setLoadingStage('analyzing');
      setLoadingMessage('');
    }
  };

  // Reset Everything (but preserve location)
  const resetConsultation = () => {
    setConversation([]);
    setRecordedAudio(null);
    setTranscription('');
    setTextInput('');
    setMedicalFiles([]);
    setFilePreviews([]);
    setSpecialistRecommendation(null);
    setUrgencyLevel(null);
    setFairnessMetrics(null);
    setShowDoctorRecommendations(false);
    setShowFindDoctorsButton(false);
    // Reset location states so user has to grant permission again
    setUserLocation(null);
    setLocationPermissionGranted(false);
    setShowLocationPrompt(false);
  };

  const formatParityMetric = (value) => {
    if (typeof value !== 'number' || Number.isNaN(value)) {
      return 'N/A';
    }
    return `${(value * 100).toFixed(1)}%`;
  };

  // Location Permission Handlers
  const handleLocationGranted = (location) => {
    console.log('📍 Location granted:', location);
    setUserLocation(location);
    setLocationPermissionGranted(true);
    setShowLocationPrompt(false);
    
    // Check if this was called from find doctors button
    if (showFindDoctorsButton) {
      // Show doctor recommendations after location is granted
      setTimeout(() => {
        setShowFindDoctorsButton(false);
        setShowDoctorRecommendations(true);
      }, 500);
    } else {
      // Original flow: proceed with diagnosis
      setTimeout(() => {
        handleSubmit();
      }, 500);
    }
  };

  const handleLocationDenied = () => {
    console.log('📍 Location permission denied');
    setLocationPermissionGranted(false);
    setShowLocationPrompt(false);
    
    // Check if this was called from find doctors button
    if (showFindDoctorsButton) {
      // Can't show doctors without location, keep the button
      alert('Location permission is required to find nearby doctors and hospitals.');
    } else {
      // Original flow: proceed with diagnosis without location
      setTimeout(() => {
        handleSubmit();
      }, 500);
    }
  };

  // Manual Doctor Search Handler
  const handleFindDoctors = () => {
    // Check if location permission is needed
    if (!locationPermissionGranted && !userLocation) {
      setShowLocationPrompt(true);
      return;
    }
    
    // If location is available, show doctor recommendations
    setShowFindDoctorsButton(false);
    setShowDoctorRecommendations(true);
  };

  // Utility Functions
  const copyToClipboard = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
      alert('Copied to clipboard!');
    } catch (err) {
      console.error('Copy failed:', err);
    }
  };

  const downloadAudio = async (audioUrl, timestamp) => {
    try {
      const response = await fetch(audioUrl);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `doctor-response-${timestamp.replace(/:/g, '-')}.wav`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Download failed:', err);
    }
  };

  const downloadTranscription = () => {
    if (!transcription) return;
    const blob = new Blob([transcription], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `transcription-${Date.now()}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // Language Selection Screen
  if (showLanguageSelector) {
    return (
      <ThemeProvider theme={theme}>
        <GlobalStyle />
        <LanguageScreen>
          <LanguageCard>
            <Logo>
              <FaStethoscope size={48} />
              <h1>HealStation AI</h1>
            </Logo>
            
            <LanguageTitle>🌐 Select Language / भाषा चुनें / भाषा निवडा</LanguageTitle>
            
            <LanguageButtons>
              <LanguageButton onClick={() => handleLanguageSelect('en')}>
                🇬🇧 English
              </LanguageButton>
              <LanguageButton onClick={() => handleLanguageSelect('hi')}>
                🇮🇳 हिंदी (Hindi)
              </LanguageButton>
              <LanguageButton onClick={() => handleLanguageSelect('mr')}>
                🇮🇳 मराठी (Marathi)
              </LanguageButton>
            </LanguageButtons>

            {/* 🚨 Emergency Button - Quick access on language selection page */}
            <EmergencyButton 
              language={language} 
              showBanner={true} 
              showQuickActions={true}
            />
            
            <Disclaimer>
              ⚠️ This AI tool is for educational purposes only. Always consult a qualified healthcare professional.
            </Disclaimer>
          </LanguageCard>
        </LanguageScreen>
      </ThemeProvider>
    );
  }

  // Main App
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <AppContainer>
        {/* Header */}
        <Header>
          <Logo>
            <FaStethoscope size={32} />
            <div>
              <h1>{t.header}</h1>
              <p>{t.subheader}</p>
            </div>
          </Logo>
          
          <HeaderControls>
            <LanguageSelect>
              <FaGlobe />
              <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="en">English</option>
                <option value="hi">हिंदी</option>
                <option value="mr">मराठी</option>
              </select>
            </LanguageSelect>
            
            <StatusBadge
              $connected={apiStatus === 'connected'}
              title={apiStatus === 'connected' ? 'Local AI server connected' : 'Cannot reach the local AI server'}
            >
              {apiStatus === 'connected'
                ? (isOnline ? '🟢 Local AI ready' : '🟢 Local AI ready (no internet)')
                : apiStatus === 'checking' ? '⏳ Connecting...' : '🔴 AI server unreachable'}
            </StatusBadge>

            <StatusBadge
              $connected={Boolean(sttHealth?.ready)}
              title={sttHealth?.error ? `STT Error: ${sttHealth.error}` : sttHealth?.ready ? `Offline STT ready (${sttHealth.model}, ${sttHealth.device})` : 'Checking STT...'}
            >
              {sttHealth === null
                ? '🎙️ STT...'
                : sttHealth.ready
                ? `🎙️ STT: Offline`
                : `🎙️ STT Error`}
            </StatusBadge>

            {/* Compute Mode Toggle */}
            <select
              id="compute-mode-select"
              value={computeMode}
              onChange={(e) => setComputeMode(e.target.value)}
              title="Choose compute tier for AI diagnosis"
              style={{
                background: computeMode === 'offline'
                  ? 'linear-gradient(135deg, #1a1a2e 0%, #16213e 100%)'
                  : computeMode === 'online'
                  ? 'linear-gradient(135deg, #0f3460 0%, #533483 100%)'
                  : 'linear-gradient(135deg, #2d5016 0%, #1a3a0a 100%)',
                color: '#e0e0e0',
                border: '1px solid rgba(255,255,255,0.25)',
                borderRadius: '8px',
                padding: '6px 10px',
                fontSize: '13px',
                fontWeight: '600',
                cursor: 'pointer',
                outline: 'none',
                letterSpacing: '0.3px',
              }}
            >
              {/* <option value="auto">⚡ Auto (Gemma → Cloud)</option> */}
              <option value="offline">🔒 Offline (Gemma 4 )</option>
              {/* <option value="online">☁️ Online (Cloud Tier)</option> */}
            </select>
            
            <AboutButton onClick={() => setShowAboutSection(true)}>
              <FaInfoCircle /> About
            </AboutButton>
            
            <AyushmanButton onClick={() => setShowAyushmanCard(true)}>
              <FaHeart /> {t.ayushman_button}
            </AyushmanButton>
            
            <ThemeButton onClick={() => setIsDarkMode(!isDarkMode)}>
              {isDarkMode ? <FaSun /> : <FaMoon />}
            </ThemeButton>
          </HeaderControls>
        </Header>

        {/* Main Content */}
        <MainContent>
          {/* Patient Panel */}
          <Panel>
            <PanelHeader>
              <FaUser size={24} />
              <div>
                <h2>{t.patient_panel}</h2>
                <p>{t.patient_desc}</p>
              </div>
            </PanelHeader>

            <PanelContent>
              {/* Step 1: Audio Recording */}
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

              {/* Step 1b: Text Input Alternative */}
              <Section>
                <SectionTitle>{t.step1_text_title}</SectionTitle>
                <SectionDesc>{t.step1_text_desc}</SectionDesc>
                
                <TextInputArea>
                  <TextInputBox
                    value={textInput}
                    onChange={(e) => setTextInput(e.target.value)}
                    placeholder={t.text_input_placeholder}
                    disabled={isGeneratingDiagnosis}
                    rows={4}
                  />
                  
                  <Status>
                    {textInput ? (
                      <span style={{color: theme.success}}>✅ {t.text_input_label} {textInput.length} characters</span>
                    ) : (
                      <span style={{color: theme.textSecondary}}>📝 {t.text_required}</span>
                    )}
                  </Status>
                  
                  {textInput && (
                    <ButtonGroup>
                      <SmallButton onClick={() => setTextInput('')}>
                        <FaTrash /> Clear Text
                      </SmallButton>
                      <SmallButton onClick={() => copyToClipboard(textInput)}>
                        <FaCopy /> Copy Text
                      </SmallButton>
                    </ButtonGroup>
                  )}
                </TextInputArea>
                
                {/* Vital Signs Input - Optional */}
                <VitalSignsInput>
                  <label>💊 Vital Signs (Optional):</label>
                  <input
                    type="text"
                    value={vitalSigns}
                    onChange={(e) => setVitalSigns(e.target.value)}
                    placeholder="e.g., BP: 140/90, Heart Rate: 85 bpm, Temp: 101°F, Oxygen: 96%"
                    disabled={isGeneratingDiagnosis}
                  />
                  <small>
                    ℹ️ If available, include blood pressure, heart rate, temperature, oxygen saturation, etc.
                  </small>
                </VitalSignsInput>
              </Section>

              {/* Step 2: File Upload */}
              <Section>
                <SectionTitle>{t.step2_title}</SectionTitle>
                <SectionDesc>{t.step2_desc}</SectionDesc>
                
                <UploadArea>
                  <UploadZone>
                    <input
                      type="file"
                      accept="image/*,application/pdf"
                      multiple
                      onChange={handleFileUpload}
                      id="file-upload"
                      disabled={medicalFiles.length >= 8}
                    />
                    <label htmlFor="file-upload">
                      <FaUpload size={32} />
                      <span>{t.upload_medical_files}</span>
                      <small>{medicalFiles.length}/8 files</small>
                    </label>
                  </UploadZone>
                  
                  <Status>
                    {medicalFiles.length === 0 ? (
                      <span style={{color: theme.textSecondary}}>📷 {t.files_optional}</span>
                    ) : (
                      <span style={{color: theme.success}}>✅ {medicalFiles.length} {t.files_uploaded}</span>
                    )}
                  </Status>
                </UploadArea>
                
                {filePreviews.length > 0 && (
                  <FileGrid>
                    {filePreviews.map((preview, index) => (
                      <FileCard key={index}>
                        <FilePreview>
                          {preview.type === 'image' ? (
                            <img src={preview.url} alt={`File ${index + 1}`} />
                          ) : (
                            <FaFilePdf size={32} color="#dc3545" />
                          )}
                        </FilePreview>
                        <FileInfo>
                          <FileName>{preview.name}</FileName>
                          <FileSize>{preview.size}</FileSize>
                        </FileInfo>
                        <RemoveButton onClick={() => removeFile(index)}>
                          ×
                        </RemoveButton>
                      </FileCard>
                    ))}
                  </FileGrid>
                )}
              </Section>

              {/* Step 3: Diagnosis */}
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
            </PanelContent>
          </Panel>

          {/* Doctor Panel */}
          <Panel>
            <PanelHeader>
              <FaUserMd size={24} />
              <div>
                <h2>{t.doctor_panel}</h2>
                <p>{t.doctor_desc}</p>
              </div>
            </PanelHeader>

            <PanelContent>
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
                    <CheckItem style={{color: medicalFiles.length > 0 ? theme.success : theme.error}}>
                      {medicalFiles.length > 0 ? '✅' : '⏳'} {t.files_required}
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
                            <UrgencyBanner $urgency={urgencyLevel}>
                              {urgencyLevel === 'high' && (
                                <>
                                  🚨 <strong>HIGH URGENCY:</strong> Seek immediate medical attention. Visit emergency room or call emergency services if symptoms worsen.
                                </>
                              )}
                              {urgencyLevel === 'medium' && (
                                <>
                                  ⚠️ <strong>MEDIUM URGENCY:</strong> Consult with a specialist within 24-48 hours. Monitor symptoms closely.
                                </>
                              )}
                              {urgencyLevel === 'low' && (
                                <>
                                  ✅ <strong>LOW URGENCY:</strong> Routine consultation recommended. Schedule appointment at your convenience.
                                </>
                              )}
                            </UrgencyBanner>
                          )}

                          {(message.fairnessMetrics || fairnessMetrics) && (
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
                          )}
                           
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
        </MainContent>

        {/* Footer */}
        <Footer>
          <p>© {new Date().getFullYear()} HealStation AI. {t.disclaimer}</p>
        </Footer>
        
        {/* Find Doctors Button */}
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
        
        {/* Doctor Recommendations */}
        {showDoctorRecommendations && specialistRecommendation && userLocation && (
          <DoctorRecommendations
            userLocation={userLocation}
            recommendedSpecialty={specialistRecommendation}
            language={language}
          />
        )}
        
        {/* Professional Loading Overlay */}
        {isGeneratingDiagnosis && (
          <DiagnosisLoading 
            stage={loadingStage} 
            message={loadingMessage}
          />
        )}
        
        {/* Location Permission Modal */}
        {showLocationPrompt && (
          <LocationPermission
            onLocationGranted={handleLocationGranted}
            onLocationDenied={handleLocationDenied}
            language={language}
          />
        )}
        
        {/* About Section Modal */}
        {showAboutSection && (
          <AboutSection onClose={() => setShowAboutSection(false)} />
        )}
        
        {/* Ayushman Bharat Health Card Modal */}
        {showAyushmanCard && (
          <AyushmanBharatCard 
            onClose={() => setShowAyushmanCard(false)}
            language={language}
            translations={t}
          />
        )}
        
        {/* Disclaimer Modal - Shows after language selection */}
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
