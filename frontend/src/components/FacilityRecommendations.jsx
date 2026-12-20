import React, { useState, useEffect, useCallback } from 'react';
import { FaHospital, FaMapMarkerAlt, FaPhone, FaClock, FaDirections, FaFilter, FaSearch, FaTimes, FaExclamationTriangle, FaCheckCircle } from 'react-icons/fa';
import axios from 'axios';

import { apiUrl, openExternal } from '../config';

import { translations, fill } from './FacilityRecommendations.translations.js';
import { RecommendationContainer, RecommendationHeader, SpecialtyBadge, LoadingSpinner, FacilityGrid, FacilityCard, FacilityHeader, FacilityIcon, FacilityInfo, FacilityDetails, FacilityActions, ActionButton, FilterSection, FilterButton, CitySearchContainer, CitySearchForm, CitySearchInput, CitySearchButton, EmptyState, ListNotice, BadgeRow } from './FacilityRecommendations.styles.js';

// CASE-07: a list of facilities that show a department, never of named doctors. Nothing here ranks by rating or
// review, because the product holds none; the list says plainly whether anybody has checked it.
const FacilityRecommendations = ({ onClose, userLocation, recommendedSpecialty, language = 'en' }) => {
  const [facilities, setFacilities] = useState([]);
  const [listInfo, setListInfo] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [mode, setMode] = useState('distance');
  const [searchCity, setSearchCity] = useState('');
  const [searchSpecialty, setSearchSpecialty] = useState('');

  const t = translations[language] || translations.en;

  const searchNearby = useCallback(async () => {
    if (!userLocation) return;
    setLoading(true);
    setError(null);
    try {
      // Only what the search needs: no diagnosis text leaves the consultation.
      const response = await axios.post(apiUrl('/api/search-doctors'), {
        latitude: userLocation.latitude,
        longitude: userLocation.longitude,
        specialty: recommendedSpecialty,
        radius: 25000,
        language,
        sort_by: 'distance',
      });
      setFacilities(response.data.doctors || []);
      setListInfo(response.data.search_params?.dataset || null);
    } catch (err) {
      console.error('Facility search failed:', err.response?.status || err.message);
      setError(t.searchFailed);
    } finally {
      setLoading(false);
    }
  }, [userLocation, recommendedSpecialty, language, t.searchFailed]);

  useEffect(() => {
    setFacilities([]);
    setError(null);
    if (!recommendedSpecialty) return;
    if (mode === 'city') return;
    if (userLocation) {
      searchNearby();
    } else {
      setMode('city');
      setSearchSpecialty(recommendedSpecialty);
    }
  }, [userLocation, recommendedSpecialty, mode, searchNearby]);

  const chooseMode = (next) => {
    if (next === mode) return;
    setFacilities([]);
    setError(null);
    setLoading(false);
    if (next === 'city' && !searchSpecialty) setSearchSpecialty(recommendedSpecialty || '');
    setMode(next);
  };

  const searchByCity = async () => {
    if (!searchCity.trim() || !searchSpecialty.trim()) {
      setError(t.cityAndSpecialtyNeeded);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await axios.post(apiUrl('/api/search-doctors-by-city'), {
        city: searchCity.trim(),
        specialty: searchSpecialty.trim(),
        language,
        sort_by: 'distance',
        user_latitude: userLocation?.latitude,
        user_longitude: userLocation?.longitude,
        limit: 20,
      });
      const found = response.data.doctors || [];
      setFacilities(found);
      setListInfo(response.data.search_params?.dataset || null);
      if (found.length === 0) {
        setError(fill(t.noResultsInCity, { specialty: searchSpecialty.trim(), city: searchCity.trim() }));
      }
    } catch (err) {
      console.error('City facility search failed:', err.response?.status || err.message);
      setError(fill(t.citySearchFailed, { city: searchCity.trim() }));
    } finally {
      setLoading(false);
    }
  };

  // Only the facility's own position leaves the device; the worker's position is not sent to the map.
  const getDirections = (facility) => {
    openExternal(`https://www.google.com/maps/dir/?api=1&destination=${facility.latitude},${facility.longitude}`);
  };

  const callFacility = (phone) => {
    window.location.href = `tel:${phone}`;
  };

  const header = (
    <RecommendationHeader>
      <div className="icon">
        <FaHospital />
      </div>
      <h3>{t.title}</h3>
      {onClose && (
        <button className="close-button" onClick={onClose} title={t.close}>
          <FaTimes />
        </button>
      )}
    </RecommendationHeader>
  );

  if (loading) {
    return (
      <RecommendationContainer>
        {header}
        <LoadingSpinner>
          <div className="spinner"></div>
          {t.loading}
        </LoadingSpinner>
      </RecommendationContainer>
    );
  }

  const checked = Boolean(listInfo?.verified);
  const listLine = listInfo
    ? `${fill(t.listName, { name: listInfo.name })} · ${listInfo.as_of ? fill(t.asOf, { date: listInfo.as_of }) : t.asOfUnknown}`
    : null;

  return (
    <RecommendationContainer>
      {header}

      <SpecialtyBadge>
        <FaHospital />
        {t.specialty}: {t.specialties[recommendedSpecialty] || recommendedSpecialty}
      </SpecialtyBadge>

      <ListNotice $checked={checked} role="note" data-testid="facility-list-notice">
        {checked ? <FaCheckCircle /> : <FaExclamationTriangle />}
        <span>
          {checked ? t.checkedNotice : t.uncheckedNotice}
          {listLine && <span className="meta">{listLine}</span>}
        </span>
      </ListNotice>

      <FilterSection>
        {[['distance', t.nearest], ['city', t.searchByCity]].map(([key, label]) => (
          <FilterButton key={key} $active={mode === key} onClick={() => chooseMode(key)}>
            <FaFilter />
            {label}
          </FilterButton>
        ))}
      </FilterSection>

      {mode === 'city' && (
        <CitySearchContainer>
          <h4>
            <FaSearch />
            {t.searchByCity}
          </h4>
          <CitySearchForm>
            <CitySearchInput type="text" placeholder={t.cityPlaceholder} aria-label={t.cityPlaceholder} value={searchCity} onChange={(e) => setSearchCity(e.target.value)} />
            <CitySearchInput type="text" placeholder={t.specialtyPlaceholder} aria-label={t.specialtyPlaceholder} value={searchSpecialty} onChange={(e) => setSearchSpecialty(e.target.value)} />
            <CitySearchButton onClick={searchByCity} disabled={!searchCity.trim() || !searchSpecialty.trim()}>
              <FaSearch />
              {t.search}
            </CitySearchButton>
          </CitySearchForm>
        </CitySearchContainer>
      )}

      {error && (
        <EmptyState role="alert">
          <p>{error}</p>
        </EmptyState>
      )}

      {!error && facilities.length === 0 && (
        <EmptyState>
          <div className="icon">
            <FaSearch />
          </div>
          <h3>{t.noResults}</h3>
          <p>{t.tryExpanding}</p>
        </EmptyState>
      )}

      {facilities.length > 0 && (
        <FacilityGrid>
          {facilities.map((facility) => (
            <FacilityCard key={facility.id || facility.name} data-testid="facility-card">
              <FacilityHeader>
                <FacilityIcon>
                  <FaHospital />
                </FacilityIcon>
                <FacilityInfo>
                  <h4>{facility.name}</h4>
                  {facility.city && <div className="clinic">{facility.city}</div>}
                </FacilityInfo>
              </FacilityHeader>

              <BadgeRow>
                <span className={facility.verified ? 'badge' : 'badge unchecked'}>{facility.verified ? t.checked : t.notChecked}</span>
                {facility.operator_type && <span className="badge">{t[facility.operator_type] || t.other}</span>}
              </BadgeRow>

              <FacilityDetails>
                <div className="detail-item">
                  <FaMapMarkerAlt />
                  {facility.distance_km} {t.away}
                </div>
                <div className="detail-item">
                  <FaClock />
                  {facility.is_24x7 ? t.open24 : t.callForHours}
                </div>
                <div className="detail-item">
                  <FaPhone />
                  {facility.phone && facility.phone !== 'Contact facility directly' ? facility.phone : t.noPhone}
                </div>
              </FacilityDetails>

              <FacilityActions>
                {facility.phone && facility.phone !== 'Contact facility directly' && (
                  <ActionButton className="primary" onClick={() => callFacility(facility.phone)}>
                    <FaPhone />
                    {t.call}
                  </ActionButton>
                )}
                <ActionButton className="secondary" onClick={() => getDirections(facility)}>
                  <FaDirections />
                  {t.directions}
                </ActionButton>
              </FacilityActions>
            </FacilityCard>
          ))}
        </FacilityGrid>
      )}
    </RecommendationContainer>
  );
};

export default FacilityRecommendations;
