import styled, { keyframes } from 'styled-components'
import { motion } from 'framer-motion'

export const pulse = keyframes`
  0%, 100% { transform: scale(1); opacity: 1; }
  50% { transform: scale(1.05); opacity: 0.9; }
`;

export const emergencyPulse = keyframes`
  0%, 100% { box-shadow: 0 0 0 0 rgba(220, 38, 38, 0.7); }
  50% { box-shadow: 0 0 0 15px rgba(220, 38, 38, 0); }
`;

export const EmergencyOverlay = styled(motion.div)`
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0, 0, 0, 0.95);
  backdrop-filter: blur(10px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 15000;
  padding: 1rem;
`;

export const EmergencyContainer = styled(motion.div)`
  background: linear-gradient(180deg, rgba(30, 30, 35, 0.98) 0%, rgba(20, 20, 25, 0.98) 100%);
  backdrop-filter: blur(25px);
  border: 2px solid ${props => props.$triageColor || '#DC2626'};
  border-radius: 25px;
  padding: 2rem;
  max-width: 600px;
  width: 100%;
  max-height: 90vh;
  overflow-y: auto;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5),
              0 0 30px ${props => props.$triageColor || '#DC2626'}40;
  position: relative;

  &::-webkit-scrollbar {
    width: 8px;
  }

  &::-webkit-scrollbar-track {
    background: rgba(255, 255, 255, 0.1);
    border-radius: 4px;
  }

  &::-webkit-scrollbar-thumb {
    background: ${props => props.$triageColor || '#DC2626'};
    border-radius: 4px;
  }
`;

export const CloseButton = styled(motion.button)`
  position: absolute;
  top: 1rem;
  right: 1rem;
  background: rgba(255, 255, 255, 0.1);
  border: none;
  border-radius: 50%;
  width: 40px;
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: rgba(255, 255, 255, 0.7);
  transition: all 0.3s ease;

  &:hover {
    background: rgba(255, 255, 255, 0.2);
    color: white;
  }
`;

export const TriageHeader = styled.div`
  text-align: center;
  margin-bottom: 1.5rem;
`;

export const TriageBadge = styled(motion.div)`
  background: ${props => props.$triageColor || '#DC2626'};
  color: white;
  padding: 0.75rem 1.5rem;
  border-radius: 50px;
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-weight: 700;
  font-size: 1.1rem;
  margin-bottom: 1rem;
  animation: ${props => props.$isCritical ? emergencyPulse : 'none'} 1.5s infinite;
  
  svg {
    font-size: 1.2rem;
  }
`;

export const TriageTitle = styled.h2`
  color: white;
  font-size: 1.8rem;
  font-weight: 700;
  margin-bottom: 0.5rem;
`;

export const TriageSubtitle = styled.p`
  color: rgba(255, 255, 255, 0.7);
  font-size: 1rem;
`;

export const ActionSection = styled.div`
  margin: 1.5rem 0;
`;

export const PrimaryActionButton = styled(motion.a)`
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 1rem;
  width: 100%;
  padding: 1.25rem 1.5rem;
  background: ${props => props.$triageColor || '#DC2626'};
  color: white;
  border: none;
  border-radius: 15px;
  font-size: 1.2rem;
  font-weight: 700;
  cursor: pointer;
  text-decoration: none;
  transition: all 0.3s ease;
  animation: ${props => props.$pulse ? pulse : 'none'} 2s infinite;

  &:hover {
    transform: translateY(-2px);
    box-shadow: 0 10px 30px ${props => props.$triageColor || '#DC2626'}50;
  }

  svg {
    font-size: 1.5rem;
  }
`;

export const SecondaryActions = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  margin-top: 1rem;
`;

export const SecondaryActionButton = styled(motion.button)`
  display: flex;
  align-items: center;
  gap: 0.75rem;
  width: 100%;
  padding: 1rem 1.25rem;
  background: rgba(255, 255, 255, 0.08);
  color: white;
  border: 1px solid rgba(255, 255, 255, 0.15);
  border-radius: 12px;
  font-size: 1rem;
  cursor: pointer;
  text-align: left;
  transition: all 0.3s ease;

  &:hover {
    background: rgba(255, 255, 255, 0.12);
    border-color: rgba(255, 255, 255, 0.25);
  }

  svg {
    font-size: 1.2rem;
    color: ${props => props.$color || '#3B82F6'};
  }

  .action-text {
    flex: 1;
  }

  .action-arrow {
    color: rgba(255, 255, 255, 0.5);
  }
`;

export const ScoreSection = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 15px;
  padding: 1.25rem;
  margin: 1.5rem 0;
`;

export const ScoreTitle = styled.h3`
  color: white;
  font-size: 1rem;
  font-weight: 600;
  margin-bottom: 1rem;
  display: flex;
  align-items: center;
  gap: 0.5rem;
`;

export const ScoreGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
`;

export const ScoreCard = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 12px;
  padding: 1rem;
  text-align: center;
  border: 1px solid ${props => {
    if (props.$riskLevel === 'HIGH' || props.$riskLevel === 'CRITICAL') return '#DC2626';
    if (props.$riskLevel === 'MODERATE') return '#F59E0B';
    return 'rgba(255, 255, 255, 0.1)';
  }};

  .score-icon {
    font-size: 1.5rem;
    margin-bottom: 0.5rem;
    color: ${props => props.$iconColor || '#4CAF50'};
  }

  .score-name {
    color: rgba(255, 255, 255, 0.7);
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-bottom: 0.25rem;
  }

  .score-value {
    color: white;
    font-size: 1.5rem;
    font-weight: 700;
  }

  .score-max {
    color: rgba(255, 255, 255, 0.5);
    font-size: 0.9rem;
  }

  .risk-level {
    font-size: 0.7rem;
    padding: 0.25rem 0.5rem;
    border-radius: 4px;
    margin-top: 0.5rem;
    background: ${props => {
      if (props.$riskLevel === 'HIGH' || props.$riskLevel === 'CRITICAL') return 'rgba(220, 38, 38, 0.2)';
      if (props.$riskLevel === 'MODERATE') return 'rgba(245, 158, 11, 0.2)';
      return 'rgba(34, 197, 94, 0.2)';
    }};
    color: ${props => {
      if (props.$riskLevel === 'HIGH' || props.$riskLevel === 'CRITICAL') return '#EF4444';
      if (props.$riskLevel === 'MODERATE') return '#FBBF24';
      return '#22C55E';
    }};
  }
`;

export const HospitalSection = styled.div`
  margin: 1.5rem 0;
`;

export const HospitalTitle = styled.h3`
  color: white;
  font-size: 1rem;
  font-weight: 600;
  margin-bottom: 1rem;
  display: flex;
  align-items: center;
  gap: 0.5rem;
`;

export const HospitalCard = styled(motion.div)`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 12px;
  padding: 1rem;
  margin-bottom: 0.75rem;
  border: 1px solid rgba(255, 255, 255, 0.1);
  cursor: pointer;
  transition: all 0.3s ease;

  &:hover {
    background: rgba(255, 255, 255, 0.08);
    border-color: #4CAF50;
  }

  .list-note {
    margin-top: 0.5rem;
    color: #FBBF24;
    font-size: 0.8rem;
    line-height: 1.35;
  }
`;

export const HospitalName = styled.div`
  color: white;
  font-weight: 600;
  font-size: 1rem;
  margin-bottom: 0.5rem;
`;

export const HospitalDetails = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  color: rgba(255, 255, 255, 0.7);
  font-size: 0.85rem;

  .detail {
    display: flex;
    align-items: center;
    gap: 0.35rem;
  }

  .badge {
    background: rgba(76, 175, 80, 0.2);
    color: #4CAF50;
    padding: 0.2rem 0.5rem;
    border-radius: 4px;
    font-size: 0.75rem;
  }
`;

export const DetectedConditions = styled.div`
  background: rgba(234, 88, 12, 0.1);
  border: 1px solid rgba(234, 88, 12, 0.3);
  border-radius: 12px;
  padding: 1rem;
  margin: 1rem 0;
`;

export const ConditionTitle = styled.h4`
  color: #F97316;
  font-size: 0.9rem;
  font-weight: 600;
  margin-bottom: 0.75rem;
  display: flex;
  align-items: center;
  gap: 0.5rem;
`;

export const ConditionList = styled.ul`
  list-style: none;
  padding: 0;
  margin: 0;

  li {
    color: rgba(255, 255, 255, 0.8);
    font-size: 0.9rem;
    padding: 0.35rem 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;

    &::before {
      content: '•';
      color: #F97316;
      font-size: 1.2rem;
    }
  }
`;

export const Disclaimer = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 10px;
  padding: 1rem;
  margin-top: 1.5rem;
  color: rgba(255, 255, 255, 0.6);
  font-size: 0.8rem;
  line-height: 1.5;
  text-align: center;
`;

export const LocationWarning = styled.div`
  background: linear-gradient(135deg, rgba(234, 88, 12, 0.2), rgba(220, 38, 38, 0.2));
  border: 1px solid rgba(234, 88, 12, 0.5);
  border-radius: 12px;
  padding: 1rem;
  margin-bottom: 1rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.75rem;
  
  .location-icon {
    font-size: 2rem;
  }
  
  .location-text {
    color: rgba(255, 255, 255, 0.9);
    font-size: 0.9rem;
    text-align: center;
    line-height: 1.4;
  }
  
  .location-subtext {
    color: rgba(255, 255, 255, 0.6);
    font-size: 0.8rem;
    text-align: center;
  }
`;

export const EnableLocationButton = styled.button`
  background: linear-gradient(135deg, #EA580C, #DC2626);
  color: white;
  border: none;
  border-radius: 8px;
  padding: 0.75rem 1.5rem;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  transition: all 0.3s ease;
  
  &:hover {
    transform: scale(1.05);
    box-shadow: 0 4px 15px rgba(220, 38, 38, 0.4);
  }
  
  &:disabled {
    opacity: 0.6;
    cursor: not-allowed;
    transform: none;
  }
`;

export const LocationStatusBadge = styled.div`
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  border-radius: 20px;
  font-size: 0.85rem;
  font-weight: 500;
  margin-bottom: 0.5rem;
  
  ${props => props.$status === 'granted' && `
    background: rgba(34, 197, 94, 0.2);
    color: #22C55E;
    border: 1px solid rgba(34, 197, 94, 0.3);
  `}
  
  ${props => props.$status === 'denied' && `
    background: rgba(239, 68, 68, 0.2);
    color: #EF4444;
    border: 1px solid rgba(239, 68, 68, 0.3);
  `}
  
  ${props => props.$status === 'pending' && `
    background: rgba(234, 179, 8, 0.2);
    color: #EAB308;
    border: 1px solid rgba(234, 179, 8, 0.3);
  `}
`;

export const LoadingContainer = styled.div`
  text-align: center;
  padding: 3rem;
  color: white;

  .spinner {
    width: 60px;
    height: 60px;
    border: 4px solid rgba(255, 255, 255, 0.1);
    border-top-color: #DC2626;
    border-radius: 50%;
    animation: spin 1s linear infinite;
    margin: 0 auto 1.5rem;
  }

  @keyframes spin {
    to { transform: rotate(360deg); }
  }

  h3 {
    font-size: 1.2rem;
    margin-bottom: 0.5rem;
  }

  p {
    color: rgba(255, 255, 255, 0.6);
  }
`;

export const SymptomInputSection = styled.div`
  margin-bottom: 1.5rem;
`;

export const SymptomInput = styled.textarea`
  width: 100%;
  padding: 1rem;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 12px;
  color: white;
  font-size: 1rem;
  resize: vertical;
  min-height: 100px;
  font-family: inherit;

  &::placeholder {
    color: rgba(255, 255, 255, 0.4);
  }

  &:focus {
    outline: none;
    border-color: #4CAF50;
    box-shadow: 0 0 0 2px rgba(76, 175, 80, 0.2);
  }
`;

export const QuickCheckButton = styled(motion.button)`
  width: 100%;
  padding: 1rem;
  background: linear-gradient(135deg, #DC2626, #B91C1C);
  color: white;
  border: none;
  border-radius: 12px;
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  margin-top: 1rem;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;

  &:hover {
    background: linear-gradient(135deg, #B91C1C, #DC2626);
  }

  &:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }
`;

export const QuickSymptomButtons = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-top: 1rem;
`;

export const QuickSymptomButton = styled(motion.button)`
  padding: 0.5rem 1rem;
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 20px;
  color: white;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover {
    background: rgba(220, 38, 38, 0.2);
    border-color: #DC2626;
  }

  &.selected {
    background: rgba(220, 38, 38, 0.3);
    border-color: #DC2626;
  }
`;
