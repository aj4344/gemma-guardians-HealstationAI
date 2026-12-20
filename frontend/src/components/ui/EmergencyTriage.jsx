// 🚨 Emergency Triage Component - Real-time Emergency Risk Scoring & Hospital Routing
import React, { useState, useEffect, useCallback } from 'react';

import { AnimatePresence } from 'framer-motion';
import {
  FaExclamationTriangle,
  FaPhoneAlt,
  FaHospital,
  FaHeartbeat,
  FaBrain,
  FaUserInjured,
  FaMapMarkerAlt,
  FaTimes,
  FaAmbulance,
  FaDirections,
  FaCheck,
  FaClock,
  FaExclamationCircle,
  FaInfoCircle,
  FaArrowRight
} from 'react-icons/fa';
import axios from 'axios';
import { API_BASE_URL, openExternal } from '../../config';

import { translations } from './EmergencyTriage.translations.js';
import { useDialog } from '../../lib/dialog.js';
import { EmergencyOverlay, EmergencyContainer, CloseButton, TriageHeader, TriageBadge, TriageTitle, TriageSubtitle, ActionSection, PrimaryActionButton, SecondaryActions, SecondaryActionButton, ScoreSection, ScoreTitle, ScoreGrid, ScoreCard, HospitalSection, HospitalTitle, HospitalCard, HospitalName, HospitalDetails, DetectedConditions, ConditionTitle, ConditionList, Disclaimer, LocationWarning, EnableLocationButton, LocationStatusBadge, LoadingContainer, SymptomInputSection, SymptomInput, QuickCheckButton, QuickSymptomButtons, QuickSymptomButton } from './EmergencyTriage.styles.js';

// ============ TRIAGE LEVEL CONFIG ============
const TRIAGE_CONFIG = {
  1: { color: '#DC2626', icon: '🚨', name: 'CRITICAL' },
  2: { color: '#EA580C', icon: '⚠️', name: 'EMERGENCY' },
  3: { color: '#FACC15', icon: '⚡', name: 'URGENT' },
  4: { color: '#22C55E', icon: '📋', name: 'STANDARD' },
  5: { color: '#3B82F6', icon: 'ℹ️', name: 'SELF-CARE' }
};

// ============ MAIN COMPONENT ============
export const EmergencyTriage = ({ 
  isOpen, 
  onClose, 
  language = 'en',
  initialSymptoms = '',
  userLocation = null,
  apiBaseUrl = API_BASE_URL
}) => {
  const [symptoms, setSymptoms] = useState(initialSymptoms);
  const [selectedQuickSymptoms, setSelectedQuickSymptoms] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [triageResult, setTriageResult] = useState(null);
  const [error, setError] = useState(null);
  const [location, setLocation] = useState(userLocation);
  const [locationStatus, setLocationStatus] = useState('pending'); // 'pending', 'granted', 'denied', 'unavailable'
  const [isRequestingLocation, setIsRequestingLocation] = useState(false);

  const t = translations[language] || translations.en;
  const dialog = useDialog(onClose, isOpen);

  // Request user location with retry logic for timeout
  const requestLocation = useCallback((retryCount = 0, useHighAccuracy = false) => {
    if (!navigator.geolocation) {
      setLocationStatus('unavailable');
      console.log('Geolocation not supported by browser');
      return;
    }

    setIsRequestingLocation(true);
    setLocationStatus('pending');
    console.log(`📍 Requesting location (attempt ${retryCount + 1}, highAccuracy: ${useHighAccuracy})...`);

    navigator.geolocation.getCurrentPosition(
      (position) => {
        console.log('✅ Location obtained:', position.coords.latitude, position.coords.longitude);
        const newLocation = {
          latitude: position.coords.latitude,
          longitude: position.coords.longitude
        };
        setLocation(newLocation);
        setLocationStatus('granted');
        setIsRequestingLocation(false);
      },
      (err) => {
        console.log('❌ Geolocation error:', err.code, err.message);
        
        // Error codes: 1 = PERMISSION_DENIED, 2 = POSITION_UNAVAILABLE, 3 = TIMEOUT
        if (err.code === 3 && retryCount < 2) {
          // Timeout - retry with different settings
          console.log(`⏳ Timeout, retrying with ${useHighAccuracy ? 'low' : 'high'} accuracy...`);
          requestLocation(retryCount + 1, !useHighAccuracy);
          return;
        }
        
        if (err.code === 2 && retryCount < 1) {
          // Position unavailable - retry once with different accuracy
          console.log('📍 Position unavailable, retrying...');
          requestLocation(retryCount + 1, !useHighAccuracy);
          return;
        }
        
        if (err.code === 1) {
          // Permission denied by user
          setLocationStatus('denied');
          console.log('🚫 Location permission denied by user');
        } else {
          // Timeout or unavailable after retries
          setLocationStatus('denied');
          console.log('⚠️ Could not get location after retries');
        }
        
        setIsRequestingLocation(false);
      },
      { 
        timeout: useHighAccuracy ? 15000 : 30000, // Longer timeout for low accuracy
        enableHighAccuracy: useHighAccuracy, 
        maximumAge: 300000 // Accept cached location up to 5 minutes old
      }
    );
  }, []);

  // Get user location on mount
  useEffect(() => {
    if (!location && locationStatus === 'pending') {
      requestLocation(0, false); // Start with low accuracy (faster on desktop)
    }
  }, [location, locationStatus, requestLocation]);

  // Re-fetch hospitals when location becomes available after triage was done without location
  useEffect(() => {
    const fetchHospitalsWithNewLocation = async () => {
      // Only proceed if we have triageResult, location, and no hospitals yet
      if (triageResult && location && locationStatus === 'granted' && 
          (!triageResult.hospitals || triageResult.hospitals.length === 0)) {
        console.log('📍 Location now available, fetching hospitals...');
        
        try {
          const allSymptoms = [symptoms, ...selectedQuickSymptoms].filter(Boolean).join(', ');
          
          const response = await axios.post(`${apiBaseUrl}/api/emergency-triage`, {
            symptoms: allSymptoms || 'general emergency',
            latitude: location.latitude,
            longitude: location.longitude,
            language: language,
            patient_info: {}
          }, {
            timeout: 30000
          });
          
          // Update triageResult with new hospitals data
          if (response.data.hospitals && response.data.hospitals.length > 0) {
            console.log(`✅ Found ${response.data.hospitals.length} hospitals near user`);
            setTriageResult(prev => ({
              ...prev,
              hospitals: response.data.hospitals,
              nearest_capable_hospital: response.data.nearest_capable_hospital
            }));
          }
        } catch (err) {
          console.error('Error fetching hospitals:', err);
        }
      }
    };
    
    fetchHospitalsWithNewLocation();
  }, [location, locationStatus, triageResult, symptoms, selectedQuickSymptoms, apiBaseUrl, language]);

  // Toggle quick symptom selection
  const toggleQuickSymptom = (symptom) => {
    setSelectedQuickSymptoms(prev => {
      if (prev.includes(symptom)) {
        return prev.filter(s => s !== symptom);
      }
      return [...prev, symptom];
    });
  };

  // Perform emergency triage
  const performTriage = useCallback(async () => {
    const allSymptoms = [symptoms, ...selectedQuickSymptoms].filter(Boolean).join(', ');
    
    if (!allSymptoms.trim()) {
      setError('Please describe your symptoms');
      return;
    }

    setIsLoading(true);
    setError(null);

    try {
      const response = await axios.post(`${apiBaseUrl}/api/emergency-triage`, {
        symptoms: allSymptoms,
        latitude: location?.latitude,
        longitude: location?.longitude,
        language: language,
        patient_info: {}
      }, {
        timeout: 30000
      });

      setTriageResult(response.data);
    } catch (err) {
      console.error('Triage error:', err);
      
      // Try quick endpoint as fallback
      try {
        // POST keeps symptoms out of the URL (and out of server access logs).
        const quickResponse = await axios.post(`${apiBaseUrl}/api/emergency-triage/quick`, {
          symptoms: allSymptoms
        }, {
          timeout: 10000
        });
        
        setTriageResult({
          ...quickResponse.data,
          hospitals: [],
          scores: null
        });
      } catch {
        setError('Unable to perform emergency assessment. Please call 108 directly.');
      }
    } finally {
      setIsLoading(false);
    }
  }, [symptoms, selectedQuickSymptoms, location, apiBaseUrl, language]);

  // Open Google Maps directions with user's actual location as origin
  const openDirections = (hospital) => {
    let url;
    
    if (location && location.latitude && location.longitude) {
      // Include user's actual location as origin for accurate directions
      url = `https://www.google.com/maps/dir/?api=1&origin=${location.latitude},${location.longitude}&destination=${hospital.latitude},${hospital.longitude}&travelmode=driving`;
      console.log(`🗺️ Opening directions from user location (${location.latitude}, ${location.longitude}) to ${hospital.name}`);
    } else {
      // Fallback: Let Google Maps determine origin (may be inaccurate)
      url = `https://www.google.com/maps/dir/?api=1&destination=${hospital.latitude},${hospital.longitude}&travelmode=driving`;
      console.log(`🗺️ Opening directions to ${hospital.name} (origin: user's device location)`);
    }
    
    openExternal(url);
  };

  if (!isOpen) return null;

  const triageLevel = triageResult?.triage_level || 5;
  const triageConfig = TRIAGE_CONFIG[triageLevel];

  return (
    <AnimatePresence>
      <EmergencyOverlay
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
      >
        <EmergencyContainer
          ref={dialog}
          role="dialog"
          aria-modal="true"
          aria-label={t.title}
          tabIndex={-1}
          $triageColor={triageResult ? triageConfig.color : '#DC2626'}
          initial={{ scale: 0.9, y: 20 }}
          animate={{ scale: 1, y: 0 }}
          exit={{ scale: 0.9, y: 20 }}
        >
          <CloseButton onClick={onClose} aria-label={t.close} title={t.close} whileHover={{ scale: 1.1 }} whileTap={{ scale: 0.9 }}>
            <FaTimes aria-hidden="true" />
          </CloseButton>

          <TriageHeader>
            <TriageBadge 
              $triageColor={triageResult ? triageConfig.color : '#DC2626'}
              $isCritical={triageLevel <= 2}
            >
              <FaAmbulance />
              {triageResult ? t.triageLevels[triageLevel] : t.title}
            </TriageBadge>
            <TriageTitle>{t.title}</TriageTitle>
            <TriageSubtitle>{t.subtitle}</TriageSubtitle>
          </TriageHeader>

          {!triageResult && !isLoading && (
            <>
              <SymptomInputSection>
                <SymptomInput
                  value={symptoms}
                  onChange={(e) => setSymptoms(e.target.value)}
                  placeholder={t.symptomsPlaceholder}
                />
                
                <QuickSymptomButtons>
                  {t.quickSymptoms.map((symptom, index) => (
                    <QuickSymptomButton
                      key={index}
                      className={selectedQuickSymptoms.includes(symptom) ? 'selected' : ''}
                      onClick={() => toggleQuickSymptom(symptom)}
                      whileHover={{ scale: 1.05 }}
                      whileTap={{ scale: 0.95 }}
                    >
                      {symptom}
                    </QuickSymptomButton>
                  ))}
                </QuickSymptomButtons>

                <QuickCheckButton
                  onClick={performTriage}
                  disabled={!symptoms.trim() && selectedQuickSymptoms.length === 0}
                  whileHover={{ scale: 1.02 }}
                  whileTap={{ scale: 0.98 }}
                >
                  <FaExclamationTriangle />
                  {t.checkSymptoms}
                </QuickCheckButton>

                {error && (
                  <div style={{ color: '#EF4444', marginTop: '1rem', textAlign: 'center' }}>
                    {error}
                  </div>
                )}
              </SymptomInputSection>

              {/* Always show 108 call button */}
              <PrimaryActionButton
                href="tel:108"
                $triageColor="#DC2626"
                whileHover={{ scale: 1.02 }}
                whileTap={{ scale: 0.98 }}
              >
                <FaPhoneAlt />
                {t.call108}
              </PrimaryActionButton>
            </>
          )}

          {isLoading && (
            <LoadingContainer>
              <div className="spinner" />
              <h3>{t.analyzing}</h3>
              <p>{t.emergency_evaluating}</p>
            </LoadingContainer>
          )}

          {triageResult && !isLoading && (
            <>
              {/* Primary Action */}
              <ActionSection>
                {triageResult.call_108 ? (
                  <PrimaryActionButton
                    href="tel:108"
                    $triageColor={triageConfig.color}
                    $pulse={triageLevel <= 2}
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                  >
                    <FaPhoneAlt />
                    {t.call108}
                  </PrimaryActionButton>
                ) : (
                  <PrimaryActionButton
                    as="button"
                    $triageColor={triageConfig.color}
                    onClick={() => {
                      if (triageResult.hospitals?.[0]) {
                        openDirections(triageResult.hospitals[0]);
                      }
                    }}
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                  >
                    <FaHospital />
                    {triageResult.primary_action?.action_text || t.findER}
                  </PrimaryActionButton>
                )}

                <SecondaryActions>
                  {triageResult.call_108 && (
                    <SecondaryActionButton
                      $color="#22C55E"
                      onClick={() => triageResult.hospitals?.[0] && openDirections(triageResult.hospitals[0])}
                    >
                      <FaHospital />
                      <span className="action-text">{t.findER}</span>
                      <FaArrowRight className="action-arrow" />
                    </SecondaryActionButton>
                  )}
                  <SecondaryActionButton as="a" href="tel:112" $color="#3B82F6">
                    <FaPhoneAlt />
                    <span className="action-text">{t.call112}</span>
                    <FaArrowRight className="action-arrow" />
                  </SecondaryActionButton>
                </SecondaryActions>
              </ActionSection>

              {/* Detected Conditions */}
              {triageResult.detected_conditions?.length > 0 && (
                <DetectedConditions>
                  <ConditionTitle>
                    <FaExclamationCircle />
                    {t.detectedConditions}
                  </ConditionTitle>
                  <ConditionList>
                    {triageResult.detected_conditions.slice(0, 5).map((condition, index) => (
                      <li key={index}>{condition}</li>
                    ))}
                  </ConditionList>
                </DetectedConditions>
              )}

              {/* Risk Scores */}
              {triageResult.scores && (
                <ScoreSection>
                  <ScoreTitle>
                    <FaHeartbeat />
                    {t.riskScores}
                  </ScoreTitle>
                  <ScoreGrid>
                    <ScoreCard 
                      $riskLevel={triageResult.scores.heart_score?.risk_level}
                      $iconColor="#EF4444"
                    >
                      <div className="score-icon"><FaHeartbeat /></div>
                      <div className="score-name">{t.cardiac}</div>
                      <div className="score-value">
                        {triageResult.scores.heart_score?.score || 0}
                        <span className="score-max">/10</span>
                      </div>
                      <div className="risk-level">
                        {triageResult.scores.heart_score?.risk_level || t.low}
                      </div>
                    </ScoreCard>
                    
                    <ScoreCard 
                      $riskLevel={triageResult.scores.befast_score?.risk_level}
                      $iconColor="#8B5CF6"
                    >
                      <div className="score-icon"><FaBrain /></div>
                      <div className="score-name">{t.stroke}</div>
                      <div className="score-value">
                        {triageResult.scores.befast_score?.score || 0}
                        <span className="score-max">/6</span>
                      </div>
                      <div className="risk-level">
                        {triageResult.scores.befast_score?.risk_level || t.low}
                      </div>
                    </ScoreCard>
                    
                    <ScoreCard 
                      $riskLevel={triageResult.scores.trauma_score?.risk_level}
                      $iconColor="#F59E0B"
                    >
                      <div className="score-icon"><FaUserInjured /></div>
                      <div className="score-name">{t.trauma}</div>
                      <div className="score-value">
                        {triageResult.scores.trauma_score?.score || 0}
                        <span className="score-max">/10</span>
                      </div>
                      <div className="risk-level">
                        {triageResult.scores.trauma_score?.risk_level || t.low}
                      </div>
                    </ScoreCard>
                  </ScoreGrid>
                </ScoreSection>
              )}

              {/* Nearby Hospitals */}
              {triageResult.hospitals?.length > 0 && locationStatus === 'granted' && (
                <HospitalSection>
                  <HospitalTitle>
                    <FaHospital />
                    {t.nearestHospitals}
                  </HospitalTitle>
                  <LocationStatusBadge $status="granted">
                    <FaMapMarkerAlt /> {t.locationEnabled || 'Location enabled - showing nearby hospitals'}
                  </LocationStatusBadge>
                  {triageResult.hospitals.slice(0, 3).map((hospital, index) => (
                    <HospitalCard
                      key={hospital.id || index}
                      onClick={() => openDirections(hospital)}
                      whileHover={{ scale: 1.01 }}
                      whileTap={{ scale: 0.99 }}
                    >
                      <HospitalName>{hospital.name}</HospitalName>
                      <HospitalDetails>
                        <div className="detail">
                          <FaMapMarkerAlt />
                          {hospital.distance_text || `${hospital.distance_km?.toFixed(1)} ${t.kmAway}`}
                        </div>
                        {hospital.estimated_travel_minutes != null && (
                          <div className="detail">
                            <FaClock />
                            {t.travelEstimate.replace('{minutes}', hospital.estimated_travel_minutes)}
                          </div>
                        )}
                        {hospital.has_emergency_room === true && (
                          <span className="badge">{t.hasER}</span>
                        )}
                        {hospital.is_24x7 === true && (
                          <span className="badge">{t.open24x7}</span>
                        )}
                      </HospitalDetails>
                      {!hospital.verified && (
                        <div className="list-note" data-testid="hospital-list-note">{t.listNotChecked}</div>
                      )}
                      {hospital.verified && hospital.data_as_of && (
                        <div className="list-note">{t.listCheckedAsOf.replace('{date}', hospital.data_as_of)}</div>
                      )}
                    </HospitalCard>
                  ))}
                </HospitalSection>
              )}

              {/* Location Required Warning */}
              {(locationStatus === 'denied' || locationStatus === 'unavailable') && (
                <LocationWarning>
                  <div className="location-icon">📍</div>
                  <div className="location-text">
                    {t.locationRequired || 'Location permission required to find nearby hospitals'}
                  </div>
                  <div className="location-subtext">
                    {t.locationDeniedMessage || 'Please enable location access in your browser to see hospitals near you'}
                  </div>
                  <EnableLocationButton 
                    onClick={() => requestLocation(0, false)}
                    disabled={isRequestingLocation}
                  >
                    <FaMapMarkerAlt />
                    {isRequestingLocation ? (t.gettingLocation || 'Getting location...') : (t.enableLocation || 'Enable Location')}
                  </EnableLocationButton>
                </LocationWarning>
              )}

              {/* Try Again Button */}
              <SecondaryActionButton
                onClick={() => {
                  setTriageResult(null);
                  setSymptoms('');
                  setSelectedQuickSymptoms([]);
                }}
                style={{ marginTop: '1rem' }}
              >
                <FaArrowRight style={{ transform: 'rotate(180deg)' }} />
                <span className="action-text">{t.emergency_assess_other}</span>
              </SecondaryActionButton>

              {/* Disclaimer */}
              <Disclaimer>
                {t.disclaimer}
              </Disclaimer>
            </>
          )}
        </EmergencyContainer>
      </EmergencyOverlay>
    </AnimatePresence>
  );
};

export default EmergencyTriage;
