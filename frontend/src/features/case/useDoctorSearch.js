import { useState } from 'react'

export function useDoctorSearch() {
  const [showLocationPrompt, setShowLocationPrompt] = useState(false);
  const [userLocation, setUserLocation] = useState(null);
  const [locationPermissionGranted, setLocationPermissionGranted] = useState(false);
  const [showDoctorRecommendations, setShowDoctorRecommendations] = useState(false);
  const [showFindDoctorsButton, setShowFindDoctorsButton] = useState(false);

  // `submit` is the consultation's submit: the original flow resumes it once location is settled.
  const handleLocationGranted = (location, submit) => {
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
        submit();
      }, 500);
    }
  };

  const handleLocationDenied = (submit) => {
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
        submit();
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

  const reset = () => {
    setShowDoctorRecommendations(false);
    setShowFindDoctorsButton(false);
    // Location is cleared so the worker has to grant permission again for the next patient.
    setUserLocation(null);
    setLocationPermissionGranted(false);
    setShowLocationPrompt(false);
  };

  return {
    showLocationPrompt,
    userLocation,
    showDoctorRecommendations,
    showFindDoctorsButton,
    setShowFindDoctorsButton,
    handleLocationGranted,
    handleLocationDenied,
    handleFindDoctors,
    reset,
  };
}
