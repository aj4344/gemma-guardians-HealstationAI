import styled from 'styled-components'

// Simplified Styled Components
export const AppContainer = styled.div`
  min-height: 100vh;
  background: ${props => props.theme.background};
  display: flex;
  flex-direction: column;
`;

export const MainContent = styled.main`
  flex: 1;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2rem;
  padding: 2rem;
  
  @media (max-width: 1024px) {
    grid-template-columns: 1fr;
    gap: 1rem;
    padding: 1rem;
  }
`;

export const Panel = styled.div`
  background: ${props => props.theme.cardBg};
  border-radius: 16px;
  box-shadow: ${props => props.theme.shadow};
  border: 1px solid ${props => props.theme.border};
  overflow: hidden;
  display: flex;
  flex-direction: column;
`;

export const PanelHeader = styled.div`
  padding: 1.5rem;
  background: rgba(255, 255, 255, 0.05);
  border-bottom: 1px solid ${props => props.theme.border};
  display: flex;
  align-items: center;
  gap: 1rem;
  color: ${props => props.theme.primary};
  
  h2 { margin: 0; font-size: 1.1rem; }
  p { margin: 0; font-size: 0.9rem; color: ${props => props.theme.textSecondary}; }
`;

export const PanelContent = styled.div`
  flex: 1;
  padding: 1.5rem;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
`;

export const Section = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 12px;
  padding: 1.5rem;
  border: 1px solid ${props => props.theme.border};
`;

export const SectionTitle = styled.h3`
  margin: 0 0 0.5rem 0;
  color: ${props => props.theme.primary};
  font-size: 1rem;
`;

export const SectionDesc = styled.p`
  margin: 0 0 1rem 0;
  color: ${props => props.theme.textSecondary};
  font-size: 0.9rem;
`;

export const Footer = styled.footer`
  background: ${props => props.theme.cardBg};
  border-top: 1px solid ${props => props.theme.border};
  padding: 1.5rem;
  text-align: center;
  
  p {
    margin: 0;
    color: ${props => props.theme.textSecondary};
    font-size: 0.8rem;
  }
`;
