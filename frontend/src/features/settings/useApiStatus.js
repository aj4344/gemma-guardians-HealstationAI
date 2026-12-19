import { useState, useEffect } from 'react'
import { getApiHealth, getSttHealth } from '../../api/client.js'

export function useApiStatus(language) {
  const [apiStatus, setApiStatus] = useState('checking');
  const [computeMode, setComputeMode] = useState('auto'); // 'auto' | 'offline' | 'online'
  const [sttHealth, setSttHealth] = useState(null);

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
        const response = await getSttHealth();
        if (!cancelled) setSttHealth(response.data);
      } catch (error) {
        console.error('STT health check failed:', error);
        if (!cancelled) setSttHealth({ ready: false, error: error.message });
      }
    };

    const checkApiConnection = async () => {
      try {
        const response = await getApiHealth();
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

  return { apiStatus, sttHealth, isOnline, computeMode, setComputeMode };
}
