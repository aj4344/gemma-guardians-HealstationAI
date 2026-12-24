import React from 'react';
import styled from 'styled-components';
import { FaHospital, FaTimes } from 'react-icons/fa';

// Information only. This app cannot check eligibility or issue a card.
// Source for the 70+ rule and the Rs 5 lakh cover:
// https://pib.gov.in/PressReleasePage.aspx?PRID=2110780

const Backdrop = styled.div`
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
  background: rgba(0, 0, 0, 0.7);
`;

const Modal = styled.div`
  width: 100%;
  max-width: 480px;
  max-height: 90vh;
  overflow-y: auto;
  padding: 1.5rem;
  border-radius: 18px;
  background: ${props => props.theme.cardBg};
  color: ${props => props.theme.text};
  border: 1px solid ${props => props.theme.border};

  li {
    margin: 0.6rem 0;
  }
`;

const Header = styled.div`
  display: flex;
  align-items: center;
  gap: 0.75rem;

  h2 {
    flex: 1;
    margin: 0;
    font-size: 1.2rem;
  }

  button {
    background: none;
    border: none;
    color: inherit;
    cursor: pointer;
    font-size: 1.1rem;
  }
`;

const TEXT = {
  en: {
    title: 'Ayushman Bharat (PM-JAY)',
    points: [
      'A government health insurance scheme: up to ₹5 lakh per family per year for hospital treatment.',
      'Who is covered depends on government lists and rules. People aged 70 or above are covered whatever their income.',
      'This app cannot check if you are covered and cannot give you a card.',
      'To check, call 14555, or visit beneficiary.nha.gov.in (needs internet).',
    ],
    close: 'Close',
  },
  hi: {
    title: 'आयुष्मान भारत (PM-JAY)',
    points: [
      'सरकारी स्वास्थ्य बीमा योजना: अस्पताल के इलाज के लिए हर परिवार को साल में ₹5 लाख तक।',
      'कौन शामिल है, यह सरकारी सूचियों और नियमों से तय होता है। 70 साल या उससे अधिक उम्र के लोग आय चाहे जो हो, शामिल हैं।',
      'यह ऐप आपकी पात्रता नहीं जाँच सकता और कार्ड नहीं दे सकता।',
      'जाँचने के लिए 14555 पर कॉल करें, या beneficiary.nha.gov.in देखें (इंटरनेट चाहिए)।',
    ],
    close: 'बंद करें',
  },
  mr: {
    title: 'आयुष्मान भारत (PM-JAY)',
    points: [
      'सरकारी आरोग्य विमा योजना: रुग्णालयातील उपचारासाठी प्रत्येक कुटुंबाला वर्षाला ₹5 लाखांपर्यंत.',
      'कोणाचा समावेश आहे हे सरकारी याद्या आणि नियमांवरून ठरते. 70 किंवा त्याहून अधिक वयाच्या लोकांचा उत्पन्न काहीही असले तरी समावेश आहे.',
      'हे ॲप तुमची पात्रता तपासू शकत नाही आणि कार्ड देऊ शकत नाही.',
      'तपासण्यासाठी 14555 वर कॉल करा, किंवा beneficiary.nha.gov.in पाहा (इंटरनेट लागेल).',
    ],
    close: 'बंद करा',
  },
};

const AyushmanBharatCard = ({ onClose, language = 'en' }) => {
  const t = TEXT[language] || TEXT.en;

  return (
    <Backdrop onClick={onClose}>
      <Modal onClick={(e) => e.stopPropagation()}>
        <Header>
          <FaHospital />
          <h2>{t.title}</h2>
          <button onClick={onClose} aria-label={t.close}><FaTimes /></button>
        </Header>
        <ul>
          {t.points.map((point) => <li key={point}>{point}</li>)}
        </ul>
      </Modal>
    </Backdrop>
  );
};

export default AyushmanBharatCard;
