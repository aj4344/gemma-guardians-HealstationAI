import { useState, useEffect } from 'react'
import { getReadiness } from '../../api/v2.js'

export function useApiStatus(language) {
  const [apiStatus, setApiStatus] = useState('checking');
  const [computeMode, setComputeMode] = useState('auto'); // 'auto' | 'offline' | 'online'
  const [sttHealth, setSttHealth] = useState(null);
  const [modelState, setModelState] = useState(null); // 'ready' | 'offline' | 'model_missing' | 'disabled'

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

    // One readiness call answers for the server, the AI model and speech-to-text. `degraded` still triages:
    // the safety rules need no model, so the app stays usable and says what is down.
    const checkApiConnection = async () => {
      try {
        const body = await getReadiness();
        if (cancelled) return;
        if (body?.status === 'ok' || body?.status === 'degraded') {
          setApiStatus('connected');
          setModelState(body.checks?.model?.state ?? null);
          const stt = body.checks?.speech_to_text?.state;
          setSttHealth({ ready: stt === 'loaded' || stt === 'not_loaded', state: stt });
          return;
        }
        throw new Error('server not ready');
      } catch (error) {
        if (cancelled) return;
        console.error('API connection failed:', error.message);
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

  return { apiStatus, sttHealth, modelState, isOnline, computeMode, setComputeMode };
}
