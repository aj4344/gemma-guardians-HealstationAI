import styled from 'styled-components'

// Audio Player Components
export const AudioContainer = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid ${props => props.theme.border};
  border-radius: 8px;
  padding: 1rem;
`;

export const DebugPanel = styled.div`
  background: rgba(0, 100, 200, 0.1);
  border: 1px solid rgba(0, 100, 200, 0.3);
  border-radius: 6px;
  padding: 0.5rem;
  margin-bottom: 0.5rem;
  font-size: 0.7rem;
`;

export const DebugTitle = styled.div`
  font-weight: bold;
  color: ${props => props.theme.primary};
  margin-bottom: 0.25rem;
`;

export const DebugMessage = styled.div`
  color: ${props => props.theme.textSecondary};
  margin: 0.1rem 0;
  font-family: monospace;
`;

export const ErrorPanel = styled.div`
  background: rgba(245, 101, 101, 0.1);
  border: 1px solid rgba(245, 101, 101, 0.3);
  border-radius: 6px;
  padding: 0.75rem;
  margin-bottom: 0.5rem;
`;

export const ErrorTitle = styled.div`
  font-weight: bold;
  color: ${props => props.theme.error};
  margin-bottom: 0.25rem;
`;

export const AudioErrorMessage = styled.div`
  color: ${props => props.theme.error};
  font-size: 0.8rem;
  margin-bottom: 0.5rem;
`;

export const RetryButton = styled.button`
  background: ${props => props.theme.dangerBg};
  color: white;
  border: none;
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.7rem;
  cursor: pointer;
  
  &:hover {
    background: ${props => props.theme.dangerBg};
  }
`;

export const LoadingIndicator = styled.div`
  text-align: center;
  color: ${props => props.theme.primary};
  font-size: 0.8rem;
  margin-bottom: 0.5rem;
  font-style: italic;
`;

export const Controls = styled.div`
  display: flex;
  align-items: center;
  gap: 1rem;
`;

export const PlayButton = styled.button`
  width: 40px;
  height: 40px;
  border-radius: 50%;
  background: ${props => 
    props.$error ? props.theme.error :
    props.disabled ? props.theme.textSecondary : 
    props.theme.primary
  };
  color: white;
  border: none;
  cursor: ${props => props.disabled ? 'not-allowed' : 'pointer'};
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.3s ease;
  opacity: ${props => props.disabled ? 0.6 : 1};
  
  &:hover:not(:disabled) {
    background: ${props => 
      props.$error ? props.theme.danger :
      props.theme.primaryHover
    };
    transform: scale(1.05);
  }
  
  &:active:not(:disabled) {
    transform: scale(0.95);
  }
`;

export const ProgressBar = styled.div`
  flex: 1;
  cursor: ${props => props.disabled ? 'default' : 'pointer'};
  height: 6px;
  background: ${props => props.theme.border};
  border-radius: 3px;
  overflow: hidden;
  opacity: ${props => props.disabled ? 0.5 : 1};
  transition: all 0.3s ease;
  border: ${props => props.$error ? `1px solid ${props.theme.error}` : 'none'};
  
  &:hover:not([disabled]) {
    height: 8px;
  }
`;

export const Progress = styled.div`
  height: 100%;
  background: ${props => props.theme.primaryBg};
  transition: width 0.1s ease;
`;

export const TimeDisplay = styled.div`
  font-size: 0.7rem;
  color: ${props => props.$error ? props.theme.error : props.theme.textSecondary};
  min-width: 70px;
  text-align: center;
`;

export const SpeedControl = styled.div`
  position: relative;
`;

export const SpeedButton = styled.button`
  display: flex;
  align-items: center;
  gap: 0.25rem;
  padding: 0.5rem 0.75rem;
  background: ${props => props.$error ? props.theme.dangerBg : props.theme.border};
  border: none;
  border-radius: 20px;
  cursor: ${props => props.disabled ? 'not-allowed' : 'pointer'};
  font-size: 0.7rem;
  color: ${props => props.$error ? 'white' : props.theme.text};
  opacity: ${props => props.disabled ? 0.5 : 1};
  
  &:hover:not(:disabled) {
    background: ${props => props.$error ? props.theme.dangerBg : props.theme.primaryBg};
    color: white;
  }
`;

export const DebugControls = styled.div`
  margin-top: 0.5rem;
  padding: 0.5rem;
  background: rgba(255, 255, 255, 0.02);
  border-radius: 4px;
  font-size: 0.7rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
  
  small {
    color: ${props => props.theme.textSecondary};
    word-break: break-all;
    max-width: 70%;
  }
`;

export const TestButton = styled.button`
  background: ${props => props.theme.primaryBg};
  color: white;
  border: none;
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.6rem;
  cursor: pointer;
  
  &:hover {
    background: ${props => props.theme.primaryBgHover};
  }
`;

// Missing Audio Player Styled Components
export const ErrorDisplay = styled.div`
  padding: 0.75rem;
  background: rgba(245, 101, 101, 0.1);
  border: 1px solid rgba(245, 101, 101, 0.3);
  border-radius: 6px;
  margin-bottom: 0.5rem;
  color: ${props => props.theme.error};
  font-size: 0.8rem;
`;

export const SpeedMenu = styled.div`
  position: absolute;
  bottom: 100%;
  right: 0;
  background: ${props => props.theme.cardBg};
  border: 1px solid ${props => props.theme.border};
  border-radius: 8px;
  box-shadow: ${props => props.theme.shadow};
  padding: 0.5rem 0;
  margin-bottom: 0.5rem;
  z-index: 100;
`;

export const SpeedOption = styled.button`
  display: block;
  width: 100%;
  padding: 0.5rem 1rem;
  background: ${props => props.$active ? props.theme.primaryBg : 'transparent'};
  color: ${props => props.$active ? 'white' : props.theme.text};
  border: none;
  cursor: pointer;
  font-size: 0.75rem;
  text-align: left;
  
  &:hover {
    background: ${props => props.$active ? props.theme.primaryBgHover : props.theme.border};
  }
`;
