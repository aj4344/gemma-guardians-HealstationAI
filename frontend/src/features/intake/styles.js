import styled from 'styled-components'

export const RecordingArea = styled.div`
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 1rem;
`;

export const TextInputArea = styled.div`
  display: flex;
  flex-direction: column;
  gap: 1rem;
`;

export const VitalSignsInput = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-top: 1rem;
  
  label {
    font-size: 0.9rem;
    font-weight: 600;
    color: ${props => props.theme.text};
  }
  
  input {
    width: 100%;
    padding: 0.75rem;
    border: 2px solid ${props => props.theme.border};
    border-radius: 8px;
    background: ${props => props.theme.cardBg};
    color: ${props => props.theme.text};
    font-size: 0.9rem;
    font-family: inherit;
    transition: all 0.3s ease;
    
    &:focus {
      outline: none;
      border-color: ${props => props.theme.primary};
      box-shadow: 0 0 0 3px rgba(66, 153, 225, 0.1);
    }
    
    &::placeholder {
      color: ${props => props.theme.textSecondary};
    }
    
    &:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }
  }
  
  small {
    font-size: 0.75rem;
    color: ${props => props.theme.textSecondary};
    font-style: italic;
  }
`;

export const TextInputBox = styled.textarea`
  width: 100%;
  min-height: 120px;
  padding: 1rem;
  border: 2px solid ${props => props.theme.border};
  border-radius: 12px;
  background: ${props => props.theme.cardBg};
  color: ${props => props.theme.text};
  font-size: 1rem;
  font-family: inherit;
  resize: vertical;
  transition: all 0.3s ease;
  
  &:focus {
    outline: none;
    border-color: ${props => props.theme.primary};
    box-shadow: 0 0 0 3px rgba(66, 153, 225, 0.1);
  }
  
  &::placeholder {
    color: ${props => props.theme.textSecondary};
  }
  
  &:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }
`;

export const RecordButton = styled.button`
  width: 70px;
  height: 70px;
  border-radius: 50%;
  border: none;
  background: ${props => props.$recording ? props.theme.dangerBg : props.theme.primaryBg};
  color: white;
  cursor: pointer;
  transition: all 0.3s ease;
  
  &:hover:not(:disabled) {
    transform: scale(1.1);
  }
  
  &:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }
`;

export const Status = styled.div`
  font-size: 0.9rem;
  text-align: center;
  padding: 0.5rem 1rem;
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.05);
`;

export const ButtonGroup = styled.div`
  display: flex;
  gap: 0.5rem;
`;

export const SmallButton = styled.button`
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  background: ${props => props.theme.primaryBg};
  color: white;
  border: none;
  border-radius: 20px;
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  
  &:hover:not(:disabled) {
    background: ${props => props.theme.primaryBgHover};
  }
`;

export const TranscriptionBox = styled.div`
  background: ${props => props.theme.cardBg};
  border-radius: 8px;
  padding: 1rem;
  border: 1px solid ${props => props.theme.border};
  width: 100%;
  text-align: left;
  
  strong {
    color: ${props => props.theme.primary};
    display: block;
    margin-bottom: 0.5rem;
  }
  
  p {
    margin: 0;
    line-height: 1.5;
  }
`;

export const TranscriptEditor = styled.textarea`
  width: 100%;
  min-height: 7rem;
  padding: 0.75rem;
  border-radius: 8px;
  border: 1px solid ${props => props.theme.border};
  background: ${props => props.theme.inputBg || props.theme.cardBg};
  color: ${props => props.theme.text};
  font: inherit;
  line-height: 1.5;
  resize: vertical;
`;

export const TranscriptNotice = styled.p`
  margin: 0.5rem 0 0;
  padding: 0.6rem 0.75rem;
  border-radius: 8px;
  background: rgba(234, 179, 8, 0.15);
  border: 1px solid rgba(234, 179, 8, 0.5);
  line-height: 1.4;
`;
