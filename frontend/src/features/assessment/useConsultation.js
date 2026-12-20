import { useCallback, useRef, useState } from 'react'
import { apiUrl } from '../../config.js'
import { getLabs, startAssessment, toFailure, watchJob } from '../../api/v2.js'

// What the worker sees while each server stage runs (names come from the job events).
const STAGES = {
  rules: { stage: 'analyzing', message: 'stage_rules' },
  assessing: { stage: 'generating', message: 'stage_assessing' },
  speaking: { stage: 'audio', message: 'stage_speaking' },
}

export function useConsultation({ language, t, transcription, textInput, vitalSigns, ensureCase, consent, onAssessed, voice = null }) {
  const [conversation, setConversation] = useState([]);
  const [isGeneratingDiagnosis, setIsGeneratingDiagnosis] = useState(false);
  const [loadingStage, setLoadingStage] = useState('analyzing');
  const [loadingMessage, setLoadingMessage] = useState('');
  const [specialistRecommendation, setSpecialistRecommendation] = useState(null);
  const [urgencyLevel, setUrgencyLevel] = useState(null);
  const [fairnessMetrics, setFairnessMetrics] = useState(null);
  const [fastPath, setFastPath] = useState(null);
  const [pendingReports, setPendingReports] = useState(0);
  const [emergencyException, setEmergencyException] = useState(false);
  const work = useRef(null);

  const addMessage = (message) =>
    setConversation((prev) => [...prev, { ...message, timestamp: new Date().toLocaleTimeString() }]);

  const handleSubmit = useCallback(async () => {
    // Typed and spoken text both count: nothing the worker entered is left out.
    let patientText = [transcription, textInput].filter(Boolean).join('\n\n');
    if (!patientText) return;
    if (vitalSigns.trim()) patientText += `\n\n[Vital Signs]: ${vitalSigns}`;

    work.current?.abort();
    const controller = new AbortController();
    work.current = controller;

    setIsGeneratingDiagnosis(true);
    setFastPath(null);
    setPendingReports(0);
    setEmergencyException(false);
    setLoadingStage('analyzing');
    setLoadingMessage(t.stage_rules);

    try {
      // Each wait below can outlast the visit: once it has ended (the screen was cleared and the record erased) nothing
      // from the work in flight may appear on the screen again (PRIV-07).
      const caseId = await ensureCase();
      if (controller.signal.aborted) return;
      const sources = [textInput && 'typed', transcription && 'transcript'].filter(Boolean);
      await consent.ensureRecorded(caseId); // without it an emergency still goes ahead; the server decides
      if (controller.signal.aborted) return;
      // A device with its own voice for the language speaks the reply itself; otherwise the server makes it.
      const started = await startAssessment(
        caseId,
        { symptoms: patientText, language, sources, speech: voice ? 'none' : 'server' },
        t.network_error,
      );
      if (controller.signal.aborted) return;
      setPendingReports(started.pendingReports);
      setEmergencyException(started.consent === 'emergency_exception');

      // The safety rules have answered: show an emergency now, whatever the full assessment does next.
      setFastPath(started.fastPath);
      if (started.fastPath?.urgency === 'high') setUrgencyLevel('high');

      if (started.consentRequired) {
        // Nothing was kept. Show what the safety rules found, and ask for the patient's consent.
        consent.markNeeded();
        addMessage({ type: 'error', content: started.consentRequired.message });
        return;
      }

      if (!started.jobId) {
        // Queue full: the rules result above stands, the worker may try again in a moment.
        addMessage({ type: 'error', content: started.queueFull.message });
        return;
      }

      const job = await watchJob(started.jobId, language, {
        signal: controller.signal,
        onProgress: ({ stage }) => {
          const shown = STAGES[stage];
          if (!shown) return;
          setLoadingStage(shown.stage);
          setLoadingMessage(t[shown.message]);
        },
      });
      if (controller.signal.aborted) return;

      // A job that ran out of time or failed may still carry the rules-based result: show it, flagged.
      const result = job.result;
      if (!result?.doctor_response) {
        throw toFailure(null, job.error?.message_localized || t.assessment_failed);
      }

      setLoadingStage('finalizing');
      const urgency = result.urgency;
      const specialist = result.specialist || 'general';
      setSpecialistRecommendation(specialist);
      setUrgencyLevel(urgency);
      setFairnessMetrics(null); // quality metrics are for clinicians and administrators, not the worker's screen

      // The values read from the case's reports, for the result table. Best effort: a report that cannot be
      // fetched just leaves its rows out; the assessment itself never waits on this failing.
      const reportIds = [...new Set((result.context?.sources || []).map((s) => /^report:([^:]+)$/.exec(s)?.[1]).filter(Boolean))]
      const labs = (
        await Promise.allSettled(reportIds.map((id) => getLabs(caseId, id, language, { signal: controller.signal })))
      )
        .filter((outcome) => outcome.status === 'fulfilled')
        .map((outcome) => outcome.value)
      if (controller.signal.aborted) return;

      addMessage({
        type: 'doctor',
        content: result.doctor_response,
        audioUrl: !voice && result.audio_url ? apiUrl(result.audio_url) : null,
        voice,
        autoPlay: true,
        specialistRecommendation: specialist,
        urgencyLevel: urgency,
        reasons: result.reasons || [],
        conflicts: result.conflicts || [],
        assessmentId: started.assessmentId,
        symptomsSent: patientText, // kept in memory only, for a problem report the worker may choose to send
        actions: result.actions || [],
        labs,
        emergencyNumbers: result.emergency_action_block?.emergency_numbers || null,
        partial: job.status !== 'SUCCEEDED',
        modelUnavailable: result.model_status === 'unavailable',
      });
      onAssessed();
    } catch (error) {
      if (controller.signal.aborted) return; // the visit ended
      // An ended session is not a fault: the sign-in screen takes over (and the visit is cleared).
      if (error.code !== 'UNAUTHORIZED') console.error('Consultation error:', error.code || error.name);
      // The server's message is localized and safe to show; a failure is never shown as "low risk" (INV-3).
      addMessage({ type: 'error', content: toFailure(error, t.network_error).message || t.assessment_failed });
    } finally {
      if (work.current === controller) {
        work.current = null;
        setIsGeneratingDiagnosis(false);
        setLoadingStage('analyzing');
        setLoadingMessage('');
      }
    }
  }, [consent, ensureCase, language, onAssessed, t, textInput, transcription, vitalSigns, voice]);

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

  const reset = useCallback(() => {
    work.current?.abort();
    work.current = null;
    setIsGeneratingDiagnosis(false);
    setEmergencyException(false);
    setLoadingStage('analyzing');
    setLoadingMessage('');
    setConversation([]);
    setSpecialistRecommendation(null);
    setUrgencyLevel(null);
    setFairnessMetrics(null);
    setFastPath(null);
    setPendingReports(0);
  }, []);

  return {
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
    reset,
  };
}
