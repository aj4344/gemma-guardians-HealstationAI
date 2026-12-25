import React, { useState, useEffect, useRef } from 'react';
import styled from 'styled-components';
import { FaHospital, FaPhone, FaDirections, FaSearch, FaTimes } from 'react-icons/fa';
import axios from 'axios';
import { media } from '../styles/breakpoints';

// Shows hospitals from the backend's offline list. The list is hand-typed and
// unchecked, so nothing here may suggest that a hospital has been verified,
// rated, or is known to offer a particular service.

const API = 'http://127.0.0.1:8001';

const Panel = styled.div`
  background: ${props => props.theme.cardBg};
  border: 1px solid ${props => props.theme.border};
  box-shadow: ${props => props.theme.shadow};
  border-radius: 20px;
  padding: 2rem;
  margin-top: 2rem;
  color: ${props => props.theme.text};

  ${media.sm} {
    padding: 1.2rem;
  }
`;

const Header = styled.div`
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 1rem;

  h3 {
    margin: 0;
    flex: 1;
    font-size: 1.3rem;
  }
`;

const Button = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.4rem;
  padding: 0.6rem 1rem;
  border-radius: 10px;
  border: 1px solid ${props => props.theme.primary};
  background: ${props => (props.$primary ? props.theme.primary : 'transparent')};
  color: ${props => (props.$primary ? 'white' : props.theme.text)};
  cursor: pointer;
  text-decoration: none;
  font-size: 0.9rem;

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`;

const CityForm = styled.form`
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 1rem 0;

  input {
    flex: 1;
    min-width: 180px;
    padding: 0.6rem 0.8rem;
    border-radius: 10px;
    border: 1px solid ${props => props.theme.border};
    background: ${props => props.theme.cardBg};
    color: ${props => props.theme.text};
  }
`;

const Notice = styled.p`
  margin: 0.75rem 0;
  font-size: 0.95rem;
`;

const Cards = styled.div`
  display: grid;
  gap: 0.75rem;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
`;

const Card = styled.div`
  border: 1px solid ${props => props.theme.border};
  border-radius: 14px;
  padding: 1rem;

  h4 {
    margin: 0 0 0.3rem;
  }

  p {
    margin: 0.2rem 0;
    font-size: 0.9rem;
    opacity: 0.85;
  }
`;

const Badge = styled.span`
  display: inline-block;
  margin-bottom: 0.4rem;
  padding: 0.15rem 0.6rem;
  border-radius: 10px;
  border: 1px solid #d97706;
  color: #d97706;
  font-size: 0.75rem;
  font-weight: 600;
`;

const Actions = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 0.6rem;
`;

const TEXT = {
  en: {
    title: 'Hospitals near you',
    suggested: 'Suggested type of doctor',
    services: 'We do not know which services each hospital has. Ask when you call.',
    near: 'Near me',
    city: 'Search by city',
    cityHint: 'City name, for example Pune',
    search: 'Search',
    loading: 'Looking in the offline list...',
    failed: 'Could not load the list. In an emergency, call 108.',
    confirm: 'Call to confirm',
    away: 'km away (straight line)',
    call: 'Call',
    directions: 'Directions (needs internet)',
    close: 'Close',
  },
  hi: {
    title: 'आपके पास के अस्पताल',
    suggested: 'सुझाए गए डॉक्टर का प्रकार',
    services: 'हमें नहीं पता कि किस अस्पताल में कौन-सी सेवा है। फ़ोन करके पूछें।',
    near: 'मेरे पास',
    city: 'शहर से खोजें',
    cityHint: 'शहर का नाम, जैसे पुणे',
    search: 'खोजें',
    loading: 'ऑफ़लाइन सूची में खोज रहे हैं...',
    failed: 'सूची नहीं खुल सकी। आपात स्थिति में 108 पर कॉल करें।',
    confirm: 'फ़ोन करके पुष्टि करें',
    away: 'किमी दूर (सीधी रेखा में)',
    call: 'कॉल करें',
    directions: 'रास्ता (इंटरनेट चाहिए)',
    close: 'बंद करें',
  },
  mr: {
    title: 'तुमच्या जवळची रुग्णालये',
    suggested: 'सुचवलेल्या डॉक्टरचा प्रकार',
    services: 'कोणत्या रुग्णालयात कोणती सेवा आहे हे आम्हाला माहीत नाही. फोन करून विचारा.',
    near: 'माझ्या जवळ',
    city: 'शहरानुसार शोधा',
    cityHint: 'शहराचे नाव, उदा. पुणे',
    search: 'शोधा',
    loading: 'ऑफलाइन यादीत शोधत आहे...',
    failed: 'यादी उघडता आली नाही. आणीबाणीत 108 वर कॉल करा.',
    confirm: 'फोन करून खात्री करा',
    away: 'किमी दूर (सरळ रेषेत)',
    call: 'कॉल करा',
    directions: 'रस्ता (इंटरनेट लागेल)',
    close: 'बंद करा',
  },
};

const DoctorRecommendations = ({ onClose, userLocation, recommendedSpecialty, language = 'en' }) => {
  const t = TEXT[language] || TEXT.en;
  const [byCity, setByCity] = useState(!userLocation);
  const [city, setCity] = useState('');
  const [hospitals, setHospitals] = useState([]);
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(false);

  // Only the newest search may update the panel, so a slow reply cannot replace it.
  const latest = useRef(0);

  const load = async (path, body) => {
    const request = ++latest.current;
    setLoading(true);
    setHospitals([]);
    setMessage('');
    try {
      const response = await axios.post(`${API}${path}`, {
        specialty: recommendedSpecialty || 'general',
        language,
        ...body,
      });
      if (request !== latest.current) return;
      setHospitals(response.data.hospitals || []);
      setMessage(response.data.message || '');
    } catch {
      if (request === latest.current) setMessage(t.failed);
    } finally {
      if (request === latest.current) setLoading(false);
    }
  };

  useEffect(() => {
    if (!byCity && userLocation) {
      load('/api/search-doctors', {
        latitude: userLocation.latitude,
        longitude: userLocation.longitude,
      });
    }
  }, [byCity, userLocation, recommendedSpecialty, language]);

  const searchCity = (event) => {
    event.preventDefault();
    if (!city.trim()) return;
    load('/api/search-doctors-by-city', {
      city: city.trim(),
      user_latitude: userLocation?.latitude,
      user_longitude: userLocation?.longitude,
    });
  };

  const directions = (hospital) => {
    const destination = hospital.latitude != null
      ? `${hospital.latitude},${hospital.longitude}`
      : encodeURIComponent(`${hospital.name}, ${hospital.address}`);
    window.open(`https://www.google.com/maps/dir/?api=1&destination=${destination}`, '_blank', 'noopener');
  };

  const showCityForm = () => {
    latest.current += 1;
    setLoading(false);
    setByCity(true);
    setHospitals([]);
    setMessage('');
  };

  return (
    <Panel>
      <Header>
        <FaHospital />
        <h3>{t.title}</h3>
        {onClose && (
          <Button onClick={onClose} aria-label={t.close}><FaTimes /></Button>
        )}
      </Header>

      {recommendedSpecialty && (
        <Notice>{t.suggested}: <strong>{recommendedSpecialty}</strong>. {t.services}</Notice>
      )}

      <Actions>
        {userLocation && (
          <Button $primary={!byCity} onClick={() => setByCity(false)}>{t.near}</Button>
        )}
        <Button $primary={byCity} onClick={showCityForm}>{t.city}</Button>
      </Actions>

      {byCity && (
        <CityForm onSubmit={searchCity}>
          <input value={city} onChange={(e) => setCity(e.target.value)} placeholder={t.cityHint} />
          <Button type="submit" $primary disabled={!city.trim() || loading}>
            <FaSearch /> {t.search}
          </Button>
        </CityForm>
      )}

      {loading && <Notice>{t.loading}</Notice>}
      {message && <Notice role="status"><strong>{message}</strong></Notice>}

      <Cards>
        {hospitals.map((hospital) => (
          <Card key={`${hospital.name}-${hospital.address}`}>
            <h4>{hospital.name}</h4>
            <Badge>{t.confirm}</Badge>
            <p>{hospital.address}</p>
            {hospital.distance_km != null && <p>{hospital.distance_km} {t.away}</p>}
            <p>{hospital.phone}</p>
            <Actions>
              {hospital.phone && (
                <Button as="a" $primary href={`tel:${hospital.phone}`}><FaPhone /> {t.call}</Button>
              )}
              <Button onClick={() => directions(hospital)}><FaDirections /> {t.directions}</Button>
            </Actions>
          </Card>
        ))}
      </Cards>
    </Panel>
  );
};

export default DoctorRecommendations;
