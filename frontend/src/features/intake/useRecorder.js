import { useState } from 'react'
import { errorDetail, transcribeRecording } from '../../api/client.js'

export function useRecorder(language) {
  const [isRecording, setIsRecording] = useState(false);
  const [mediaRecorder, setMediaRecorder] = useState(null);
  const [recordedAudio, setRecordedAudio] = useState(null);
  const [transcription, setTranscription] = useState('');
  const [isTranscribing, setIsTranscribing] = useState(false);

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
      const response = await transcribeRecording(audioBlob, language);

      setTranscription(response.data.text);
    } catch (error) {
      console.error('Transcription failed:', error);
      alert(errorDetail(error) || 'Failed to transcribe audio. Please try again.');
      setRecordedAudio(null);
    } finally {
      setIsTranscribing(false);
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

  const reset = () => {
    setRecordedAudio(null);
    setTranscription('');
  };

  return { isRecording, recordedAudio, transcription, isTranscribing, toggleRecording, downloadTranscription, reset };
}
