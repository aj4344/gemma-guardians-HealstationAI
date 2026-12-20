import styled from 'styled-components'

export const Header = styled.header`
  background: ${props => props.theme.cardBg};
  border-bottom: 1px solid ${props => props.theme.border};
  padding: 1rem 2rem;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 0.75rem 1rem;
  box-shadow: ${props => props.theme.shadow};

  /* On a phone the controls drop under the title; without this the row is wider than the screen and the whole page
     shrinks to fit it, which makes every word tiny. */
  @media (max-width: 768px) {
    padding: 0.75rem 1rem;
  }
`;

export const Logo = styled.div`
  display: flex;
  align-items: center;
  gap: 1rem;
  color: ${props => props.theme.primary};
  
  h1 { margin: 0; font-size: 1.2rem; }
  p { margin: 0; font-size: 0.9rem; color: ${props => props.theme.textSecondary}; }
`;

export const HeaderControls = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem 1rem;
`;

export const AboutButton = styled.button`
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 1.2rem;
  background: rgba(66, 153, 225, 0.15);
  border: 1px solid rgba(66, 153, 225, 0.3);
  border-radius: 12px;
  color: ${props => props.theme.text};
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.3s ease;
  
  &:hover {
    background: rgba(66, 153, 225, 0.25);
    transform: translateY(-2px);
    box-shadow: 0 4px 12px rgba(66, 153, 225, 0.2);
  }
`;

export const AyushmanButton = styled.button`
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.6rem 1.2rem;
  background: linear-gradient(135deg, rgba(255, 153, 51, 0.15), rgba(19, 136, 8, 0.15));
  border: 1px solid rgba(255, 153, 51, 0.3);
  border-radius: 12px;
  color: ${props => props.theme.text};
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.3s ease;
  
  &:hover {
    background: linear-gradient(135deg, rgba(255, 153, 51, 0.25), rgba(19, 136, 8, 0.25));
    transform: translateY(-2px);
    box-shadow: 0 4px 12px rgba(255, 153, 51, 0.3);
  }
`;

export const LanguageSelect = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  
  select {
    background: ${props => props.theme.cardBg};
    border: 1px solid ${props => props.theme.border};
    color: ${props => props.theme.text};
    padding: 0.5rem 1rem;
    border-radius: 8px;
    outline: none;
  }
`;

export const StatusBadge = styled.div`
  padding: 0.5rem 1rem;
  border-radius: 20px;
  font-size: 0.75rem;
  font-weight: 600;
  background: ${props => props.$connected ? 'rgba(72, 187, 120, 0.1)' : 'rgba(245, 101, 101, 0.1)'};
  color: ${props => props.$connected ? props.theme.success : props.theme.error};
  border: 1px solid ${props => props.$connected ? 'rgba(72, 187, 120, 0.3)' : 'rgba(245, 101, 101, 0.3)'};
`;

export const ThemeButton = styled.button`
  width: 48px;
  height: 48px;
  background: ${props => props.theme.primaryBg};
  border: none;
  color: white;
  border-radius: 50%;
  cursor: pointer;
  transition: all 0.3s ease;
  
  &:hover {
    transform: scale(1.1);
  }
`;

// Language Selection Components
export const LanguageScreen = styled.div`
  min-height: 100vh;
  background: ${props => props.theme.background};
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem;
`;

export const LanguageCard = styled.div`
  background: ${props => props.theme.cardBg};
  border-radius: 20px;
  box-shadow: ${props => props.theme.shadow};
  padding: 3rem;
  max-width: 500px;
  width: 100%;
  text-align: center;
`;

export const LanguageTitle = styled.h1`
  font-size: 1.5rem;
  font-weight: 700;
  color: ${props => props.theme.text};
  margin: 2rem 0 1rem;
`;

export const LanguageButtons = styled.div`
  display: flex;
  flex-direction: column;
  gap: 1rem;
  margin: 2rem 0;
`;

export const LanguageButton = styled.button`
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 1rem 1.5rem;
  background: rgba(255, 255, 255, 0.05);
  border: 2px solid transparent;
  border-radius: 12px;
  cursor: pointer;
  transition: all 0.3s ease;
  color: ${props => props.theme.text};
  font-size: 1rem;
  
  &:hover {
    border-color: ${props => props.theme.primary};
    background: ${props => props.theme.primary}20;
  }
`;

export const Disclaimer = styled.p`
  color: ${props => props.theme.textSecondary};
  font-size: 0.8rem;
  margin-top: 2rem;
  padding: 1rem;
  background: rgba(255, 255, 255, 0.05);
  border-radius: 8px;
  line-height: 1.5;
`;
