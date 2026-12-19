import React, { useState, useEffect, useCallback } from 'react';

import { 
  FaUserMd, FaStar, FaMapMarkerAlt, FaPhone, FaGlobe, 
  FaClock, FaDirections, FaHeart, FaFilter, FaSearch,
  FaStethoscope, FaEye, FaBone, FaBrain, FaHeartbeat,
  FaChild, FaVenus, FaLungs, FaUserCheck, FaTimes,
  FaHospital, FaFlask, FaHeadphones
} from 'react-icons/fa';
import axios from 'axios';

import { apiUrl, openExternal } from '../config';

import { RecommendationContainer, RecommendationHeader, SpecialtyBadge, LoadingSpinner, DoctorGrid, DoctorCard, DoctorHeader, DoctorAvatar, DoctorInfo, DoctorRating, DoctorDetails, DoctorActions, ActionButton, FilterSection, FilterButton, CitySearchContainer, CitySearchForm, CitySearchInput, CitySearchButton, EmptyState } from './DoctorRecommendations.styles.js';

// Use existing icons instead of importing new ones
const FaKidney = FaStethoscope;   // Using stethoscope icon for kidney
const FaEarListen = FaHeadphones; // Using headphones icon for ear


const DoctorRecommendations = ({ 
  onClose,
  userLocation, 
  recommendedSpecialty, 
  language = 'en' 
}) => {
  const [doctors, setDoctors] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [selectedFilter, setSelectedFilter] = useState('distance');
  const [showCitySearch, setShowCitySearch] = useState(false);
  const [searchCity, setSearchCity] = useState('');
  const [searchSpecialty, setSearchSpecialty] = useState('');

  const translations = {
    en: {
      no_rating: "No rating",
      close: "Close",
      title: "🏥 Medical Facilities Near You",
      specialty: "Recommended for",
      loading: "Finding medical facilities in your area...",
      error: "Unable to find medical facilities. Please try again.",
      no_results: "No medical facilities found in your area.",
      try_expanding: "Try expanding your search radius.",
      filters: {
        distance: "Nearest",
        rating: "Top Rated",
        reviews: "Most Reviews",
        city_search: "Search by City"
      },
      rating: "Rating",
      reviews: "reviews",
      verified_hospital: "Verified Hospital",
      no_reviews: "No reviews available",
      distance: "away",
      call: "Call Hospital",
      directions: "Directions",
      website: "Website",
      hours: "Hours",
      specialties: {
        dermatologist: "Dermatologist",
        cardiologist: "Cardiologist",
        orthopedic: "Orthopedic Surgeon",
        ophthalmologist: "Ophthalmologist",
        neurologist: "Neurologist",
        psychiatrist: "Psychiatrist",
        pediatrician: "Pediatrician",
        gynecologist: "Gynecologist",
        pulmonologist: "Pulmonologist",
        urologist: "Urologist",
        nephrologist: "Nephrologist",
        vascular: "Vascular Surgeon",
        ent: "ENT Specialist",
        endocrinologist: "Endocrinologist",
        general: "General Practitioner"
      }
    },
    hi: {
      no_rating: "रेटिंग नहीं",
      close: "बंद करें",
      title: "🩺 आपके पास अनुशंसित डॉक्टर",
      specialty: "अनुशंसित विशेषता",
      loading: "आपके क्षेत्र में सर्वश्रेष्ठ डॉक्टर खोज रहे हैं...",
      error: "डॉक्टर नहीं मिले। कृपया पुनः प्रयास करें।",
      no_results: "आपके क्षेत्र में कोई डॉक्टर नहीं मिले।",
      try_expanding: "अपने खोज क्षेत्र का विस्तार करने का प्रयास करें।",
      filters: {
        distance: "निकटतम",
        rating: "शीर्ष रेटेड",
        reviews: "अधिकांश समीक्षाएं",
        city_search: "शहर द्वारा खोजें"
      },
      rating: "रेटिंग",
      reviews: "समीक्षाएं",
      distance: "दूर",
      call: "कॉल करें",
      directions: "दिशा",
      website: "वेबसाइट",
      hours: "समय",
      specialties: {
        dermatologist: "त्वचा विशेषज्ञ",
        cardiologist: "हृदय विशेषज्ञ",
        orthopedic: "आर्थोपेडिक सर्जन",
        ophthalmologist: "नेत्र विशेषज्ञ",
        neurologist: "न्यूरोलॉजिस्ट",
        psychiatrist: "मनोचिकित्सक",
        pediatrician: "बाल चिकित्सक",
        gynecologist: "स्त्री रोग विशेषज्ञ",
        pulmonologist: "फेफड़ों के विशेषज्ञ",
        urologist: "मूत्र रोग विशेषज्ञ",
        nephrologist: "गुर्दा रोग विशेषज्ञ",
        vascular: "वैस्कुलर सर्जन",
        ent: "ईएनटी विशेषज्ञ",
        endocrinologist: "अंतःस्रावी विशेषज्ञ",
        general: "सामान्य चिकित्सक"
      }
    },
    mr: {
      no_rating: "रेटिंग नाही",
      close: "बंद करा",
      title: "🩺 तुमच्या जवळचे शिफारस केलेले डॉक्टर",
      specialty: "शिफारस केलेली विशेषता",
      loading: "तुमच्या क्षेत्रातील सर्वोत्तम डॉक्टर शोधत आहे...",
      error: "डॉक्टर सापडले नाहीत. कृपया पुन्हा प्रयत्न करा.",
      no_results: "तुमच्या क्षेत्रात कोणतेही डॉक्टर सापडले नाहीत.",
      try_expanding: "तुमच्या शोध क्षेत्राचा विस्तार करण्याचा प्रयत्न करा.",
      filters: {
        distance: "जवळचे",
        rating: "उच्च रेटेड",
        reviews: "अधिक पुनरावलोकन",
        city_search: "शहरानुसार शोध"
      },
      rating: "रेटिंग",
      reviews: "पुनरावलोकन",
      distance: "दूर",
      call: "कॉल करा",
      directions: "दिशा",
      website: "वेबसाइट",
      hours: "वेळ",
      specialties: {
        dermatologist: "त्वचा तज्ञ",
        cardiologist: "हृदय तज्ञ",
        orthopedic: "हाडांचे सर्जन",
        ophthalmologist: "नेत्र तज्ञ",
        neurologist: "न्यूरोलॉजिस्ट",
        psychiatrist: "मानसिक आरोग्य तज्ञ",
        pediatrician: "बाल तज्ञ",
        gynecologist: "स्त्री रोग तज्ञ",
        pulmonologist: "फुफ्फुसाचे तज्ञ",
        urologist: "मूत्रमार्ग तज्ञ",
        nephrologist: "मूत्रपिंड तज्ञ",
        vascular: "रक्तवाहिन्या सर्जन",
        ent: "कान, नाक, घसा तज्ञ",
        endocrinologist: "अंतःस्त्रावी तज्ञ",
        general: "सामान्य डॉक्टर"
      }
    }
  };

  const t = translations[language] || translations.en;

  const specialtyIcons = {
    dermatologist: <FaStethoscope />,
    cardiologist: <FaHeartbeat />,
    orthopedic: <FaBone />,
    ophthalmologist: <FaEye />,
    neurologist: <FaBrain />,
    psychiatrist: <FaBrain />,
    pediatrician: <FaChild />,
    gynecologist: <FaVenus />,
    pulmonologist: <FaLungs />,
    urologist: <FaUserMd />, 
    nephrologist: <FaKidney />,
    vascular: <FaHeart />, // Using heart icon for vascular surgeons who deal with blood vessels
    ent: <FaEarListen />,
    endocrinologist: <FaFlask />,
    general: <FaUserCheck />
  };

  const searchDoctors = useCallback(async () => {
    if (!userLocation) return;
    setLoading(true);
    setError(null);

    try {
      // Only what the search needs: no diagnosis text leaves the consultation.
      const response = await axios.post(apiUrl('/api/search-doctors'), {
        latitude: userLocation.latitude,
        longitude: userLocation.longitude,
        specialty: recommendedSpecialty,
        radius: 25000, // 25km radius
        language: language,
        sort_by: selectedFilter,
      });
      setDoctors(response.data.doctors || []);
    } catch (err) {
      console.error('Doctor search failed:', err.response?.data || err.message);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [userLocation, recommendedSpecialty, language, selectedFilter]);

  useEffect(() => {
    // Clear previous results when switching filters
    setDoctors([]);
    setError(null);

    if (selectedFilter === 'city_search') {
      setShowCitySearch(true);
      return;
    }

    setShowCitySearch(false);
    if (!recommendedSpecialty) return;

    if (userLocation) {
      searchDoctors();
    } else {
      // Without location, fall back to searching by city name.
      setSelectedFilter('city_search');
      setShowCitySearch(true);
      setSearchCity('Pune'); // Default city
      setSearchSpecialty(recommendedSpecialty);
    }
  }, [userLocation, recommendedSpecialty, selectedFilter, searchDoctors]);

  const handleFilterChange = (newFilter) => {
    // Clear previous results immediately
    setDoctors([]);
    setError(null);
    setLoading(false);
    
    // Clear city search data when switching away from city search
    if (selectedFilter === 'city_search' && newFilter !== 'city_search') {
      setSearchCity('');
      setSearchSpecialty('');
    }
    
    setSelectedFilter(newFilter);
  };

  const searchDoctorsByCity = async () => {
    if (!searchCity.trim() || !searchSpecialty.trim()) {
      setError('Please enter both city and specialty');
      return;
    }

    setLoading(true);
    setError(null);
    
    try {
      const response = await axios.post(apiUrl('/api/search-doctors-by-city'), {
        city: searchCity.trim(),
        specialty: searchSpecialty.trim(),
        language: language,
        sort_by: 'distance',
        user_latitude: userLocation?.latitude,
        user_longitude: userLocation?.longitude,
        limit: 20
      });
      
      setDoctors(response.data.doctors || []);
      if (response.data.doctors.length === 0) {
        setError(`No ${searchSpecialty} specialists found in ${searchCity}. Try a different city or specialty.`);
      }
    } catch (err) {
      console.error('City-based doctor search failed:', err);
      setError(`Failed to search for doctors in ${searchCity}. Please try again.`);
    } finally {
      setLoading(false);
    }
  };

  const renderStars = (rating) => {
    const stars = [];
    const fullStars = Math.floor(rating);
    const hasHalfStar = rating % 1 !== 0;
    
    for (let i = 0; i < fullStars; i++) {
      stars.push(<FaStar key={i} color="#FFD700" />);
    }
    
    if (hasHalfStar) {
      stars.push(<FaStar key="half" color="#FFD700" style={{ opacity: 0.5 }} />);
    }
    
    const emptyStars = 5 - Math.ceil(rating);
    for (let i = 0; i < emptyStars; i++) {
      stars.push(<FaStar key={`empty-${i}`} color="#E2E8F0" />);
    }
    
    return stars;
  };

  const getDirections = (doctor) => {
    const url = `https://www.google.com/maps/dir/?api=1&destination=${doctor.latitude},${doctor.longitude}`;
    openExternal(url);
  };

  const callDoctor = (phone) => {
    window.location.href = `tel:${phone}`;
  };

  const visitWebsite = (website) => {
    openExternal(website);
  };

  if (loading) {
    return (
      <RecommendationContainer>
        <RecommendationHeader>
          <div className="icon">
            <FaUserMd />
          </div>
          <h3>{t.title}</h3>
          {onClose && (
            <button className="close-button" onClick={onClose} title={t.close}>
              <FaTimes />
            </button>
          )}
        </RecommendationHeader>
        <LoadingSpinner>
          <div className="spinner"></div>
          {t.loading}
        </LoadingSpinner>
      </RecommendationContainer>
    );
  }

  if (error) {
    return (
      <RecommendationContainer>
        <RecommendationHeader>
          <div className="icon">
            <FaUserMd />
          </div>
          <h3>{t.title}</h3>
          {onClose && (
            <button className="close-button" onClick={onClose} title={t.close}>
              <FaTimes />
            </button>
          )}
        </RecommendationHeader>
        <EmptyState>
          <div className="icon">
            <FaUserMd />
          </div>
          <h3>{t.error}</h3>
          <p>{error}</p>
        </EmptyState>
      </RecommendationContainer>
    );
  }

  return (
    <RecommendationContainer>
      <RecommendationHeader>
        <div className="icon">
          <FaUserMd />
        </div>
        <h3>{t.title}</h3>
        {onClose && (
          <button className="close-button" onClick={onClose} title={t.close}>
            <FaTimes />
          </button>
        )}
      </RecommendationHeader>

      <SpecialtyBadge>
        {specialtyIcons[recommendedSpecialty]}
        {t.specialty}: {t.specialties[recommendedSpecialty]}
      </SpecialtyBadge>

      <FilterSection>
        {Object.entries(t.filters).map(([key, label]) => (
          <FilterButton
            key={key}
            $active={selectedFilter === key}
            onClick={() => handleFilterChange(key)}
          >
            <FaFilter />
            {label}
          </FilterButton>
        ))}
      </FilterSection>

      {showCitySearch && (
        <CitySearchContainer>
          <h4>
            <FaSearch />
            {language === 'hi' ? 'शहर द्वारा खोजें' : 
             language === 'mr' ? 'शहरानुसार शोध' : 
             'Search by City'}
          </h4>
          <CitySearchForm>
            <CitySearchInput
              type="text"
              placeholder={language === 'hi' ? 'शहर का नाम दर्ज करें (जैसे मुंबई, दिल्ली)' : 
                          language === 'mr' ? 'शहराचे नाव टाका (जसे मुंबई, दिल्ली)' :
                          'Enter city name (e.g., Mumbai, Delhi, Bangalore)'}
              value={searchCity}
              onChange={(e) => setSearchCity(e.target.value)}
            />
            <CitySearchInput
              type="text"
              placeholder={language === 'hi' ? 'विशेषता दर्ज करें (जैसे कार्डियोलॉजिस्ट, त्वचा विशेषज्ञ)' : 
                          language === 'mr' ? 'तज्ञता टाका (जसे कार्डियोलॉजिस्ट, त्वचा तज्ञ)' :
                          'Enter specialty (e.g., cardiologist, dermatologist)'}
              value={searchSpecialty}
              onChange={(e) => setSearchSpecialty(e.target.value)}
            />
            <CitySearchButton 
              onClick={searchDoctorsByCity}
              disabled={!searchCity.trim() || !searchSpecialty.trim() || loading}
            >
              <FaSearch />
              {language === 'hi' ? 'खोजें' : 
               language === 'mr' ? 'शोध' : 
               'Search'}
            </CitySearchButton>
          </CitySearchForm>
        </CitySearchContainer>
      )}

      {doctors.length === 0 ? (
        <EmptyState>
          <div className="icon">
            <FaSearch />
          </div>
          <h3>{t.no_results}</h3>
          <p>{t.try_expanding}</p>
        </EmptyState>
      ) : (
        <DoctorGrid>
          {doctors.map((doctor, index) => (
            <DoctorCard key={index}>
              <DoctorHeader>
                <DoctorAvatar>
                  {doctor.name.split(' ').map(n => n[0]).join('').slice(0, 2)}
                </DoctorAvatar>
                <DoctorInfo>
                  <h4>{doctor.name}</h4>
                  <div className="specialty">{doctor.specialty}</div>
                  <div className="clinic">{doctor.clinic_name}</div>
                </DoctorInfo>
              </DoctorHeader>

              <DoctorRating>
                <div className="stars">
                  {doctor.rating ? renderStars(doctor.rating) : renderStars(0)}
                </div>
                {doctor.rating && doctor.rating > 0 ? (
                  <>
                    <span className="rating-value">{doctor.rating}</span>
                    <span className="review-count">
                      ({doctor.review_count || 0} {doctor.review_count === 1 ? 'review' : 'reviews'})
                    </span>
                  </>
                ) : (
                  <>
                    <span className="rating-value">{t.no_rating}</span>
                    <span className="review-count">
                      {doctor.hospital_verified ? 
                        '(Verified Hospital - No reviews needed)' : 
                        '(No user reviews available)'
                      }
                    </span>
                  </>
                )}
              </DoctorRating>

              <DoctorDetails>
                <div className="detail-item">
                  <FaMapMarkerAlt />
                  {doctor.distance}km {t.distance}
                </div>
                <div className="detail-item">
                  <FaClock />
                  {doctor.hours || 'Call for hours'}
                </div>
                <div className="detail-item">
                  <FaPhone />
                  {doctor.phone && doctor.phone !== 'N/A' ? doctor.phone : 'N/A'}
                </div>
                <div className="detail-item">
                  <FaUserCheck />
                  {doctor.source === 'VerifiedHospitalDatabase' ? 
                    'Verified Hospital' : 
                    'Real Location Data'
                  }
                </div>
              </DoctorDetails>

              <DoctorActions>
                {doctor.phone && doctor.phone !== 'N/A' && (
                  <ActionButton 
                    className="primary" 
                    onClick={() => callDoctor(doctor.phone)}
                  >
                    <FaPhone />
                    {t.call}
                  </ActionButton>
                )}
                <ActionButton 
                  className="secondary" 
                  onClick={() => getDirections(doctor)}
                >
                  <FaDirections />
                  {t.directions}
                </ActionButton>
                {doctor.website && (
                  <ActionButton 
                    className="secondary" 
                    onClick={() => visitWebsite(doctor.website)}
                  >
                    <FaGlobe />
                    {t.website}
                  </ActionButton>
                )}
              </DoctorActions>
            </DoctorCard>
          ))}
        </DoctorGrid>
      )}
    </RecommendationContainer>
  );
};

export default DoctorRecommendations;
