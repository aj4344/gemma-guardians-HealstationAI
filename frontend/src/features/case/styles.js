import styled from 'styled-components'

// Find Doctors Button Components
export const FindDoctorsButtonContainer = styled.div`
  position: fixed;
  bottom: 2rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: 1000;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.5rem;
  max-width: 320px;
  
  @media (max-width: 768px) {
    position: fixed;
    bottom: 1rem;
    left: 50%;
    transform: translateX(-50%);
    max-width: 90vw;
  }
`;

export const FindDoctorsButton = styled.button`
  background: linear-gradient(135deg, #4299e1 0%, #48bb78 100%);
  color: white;
  border: none;
  padding: 1.2rem 2.5rem;
  border-radius: 50px;
  font-size: 1.1rem;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 8px 25px rgba(66, 153, 225, 0.3);
  transition: all 0.3s ease;
  white-space: nowrap;
  position: relative;
  overflow: hidden;
  animation: pulse 2s infinite;
  
  &::before {
    content: '';
    position: absolute;
    top: 0;
    left: -100%;
    width: 100%;
    height: 100%;
    background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.2), transparent);
    transition: left 0.5s;
  }
  
  &:hover::before {
    left: 100%;
  }
  
  &:hover {
    transform: translateY(-3px);
    box-shadow: 0 12px 30px rgba(66, 153, 225, 0.4);
    background: linear-gradient(135deg, #3182ce 0%, #38a169 100%);
  }
  
  &:active {
    transform: translateY(-1px);
  }
  
  @keyframes pulse {
    0%, 100% {
      box-shadow: 0 8px 25px rgba(66, 153, 225, 0.3);
    }
    50% {
      box-shadow: 0 10px 30px rgba(66, 153, 225, 0.5);
    }
  }
  
  @media (max-width: 768px) {
    padding: 1rem 2rem;
    font-size: 1rem;
  }
`;

export const FindDoctorsDescription = styled.p`
  color: ${props => props.theme.textSecondary};
  font-size: 0.9rem;
  text-align: center;
  margin: 0;
  padding: 0.75rem 1.5rem;
  background: ${props => props.theme.cardBg};
  border-radius: 25px;
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.15);
  border: 1px solid ${props => props.theme.border};
  backdrop-filter: blur(10px);
  font-weight: 500;
  
  @media (max-width: 768px) {
    font-size: 0.8rem;
    padding: 0.5rem 1rem;
  }
`;
