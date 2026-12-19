import { useState } from 'react'
import { errorDetail, getAudioStatus, getDoctorResponse } from '../../api/client.js'
import { apiUrl } from '../../config.js'

export function useConsultation({ language, computeMode, transcription, textInput, vitalSigns, medicalFiles, onAssessed }) {
  const [conversation, setConversation] = useState([]);
  const [isGeneratingDiagnosis, setIsGeneratingDiagnosis] = useState(false);
  const [loadingStage, setLoadingStage] = useState('analyzing');
  const [loadingMessage, setLoadingMessage] = useState('');
  const [specialistRecommendation, setSpecialistRecommendation] = useState(null);
  const [urgencyLevel, setUrgencyLevel] = useState(null);
  const [fairnessMetrics, setFairnessMetrics] = useState(null);

  // Submit Consultation
  // Poll for audio file readiness (optimized for speed)
  const pollAudioStatus = async (filename, maxAttempts = 20) => {
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      try {
        const response = await getAudioStatus(filename);
        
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
      const response = await getDoctorResponse({
        patient_text: patientText,
        typed_text: textInput || null,
        transcription_text: transcription || null,
        language: language,
        image_data: imageDataList,
        pdf_data: pdfDataList,
        image_count: imageDataList.length,
        pdf_count: pdfDataList.length,
        execution_mode: computeMode === 'auto' ? null : computeMode,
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
          onAssessed();
        } else {
          console.log('🔘 Not showing find doctors button - no specialist recommendation');
        }
      }
      
    } catch (error) {
      console.error('Consultation error:', error);
      
      const errorMessage = {
        type: 'error',
        // The server sends a localized, patient-safe explanation in `detail`.
        content: errorDetail(error) || `Error: ${error.message}`,
        timestamp: new Date().toLocaleTimeString()
      };
      
      setConversation(prev => [...prev, errorMessage]);
    } finally {
      setIsGeneratingDiagnosis(false);
      setLoadingStage('analyzing');
      setLoadingMessage('');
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

  const reset = () => {
    setConversation([]);
    setSpecialistRecommendation(null);
    setUrgencyLevel(null);
    setFairnessMetrics(null);
  };

  return {
    conversation,
    isGeneratingDiagnosis,
    loadingStage,
    loadingMessage,
    specialistRecommendation,
    urgencyLevel,
    fairnessMetrics,
    handleSubmit,
    downloadAudio,
    reset,
  };
}
