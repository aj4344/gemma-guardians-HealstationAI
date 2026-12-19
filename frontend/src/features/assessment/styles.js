import styled from 'styled-components'

export const UrgencyBanner = styled.div`
  padding: 1rem;
  border-radius: 12px;
  margin: 1rem 0;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  font-size: 0.95rem;
  animation: slideIn 0.3s ease-out;
  
  @keyframes slideIn {
    from {
      opacity: 0;
      transform: translateY(-10px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }
  
  ${props => {
    if (props.$urgency === 'high') {
      return `
        background: linear-gradient(135deg, rgba(239, 68, 68, 0.15) 0%, rgba(220, 38, 38, 0.15) 100%);
        border: 2px solid rgba(239, 68, 68, 0.5);
        color: #ef4444;
      `;
    } else if (props.$urgency === 'medium') {
      return `
        background: linear-gradient(135deg, rgba(249, 115, 22, 0.15) 0%, rgba(234, 88, 12, 0.15) 100%);
        border: 2px solid rgba(249, 115, 22, 0.5);
        color: #f97316;
      `;
    } else {
      return `
        background: linear-gradient(135deg, rgba(34, 197, 94, 0.15) 0%, rgba(22, 163, 74, 0.15) 100%);
        border: 2px solid rgba(34, 197, 94, 0.5);
        color: #22c55e;
      `;
    }
  }}
`;

export const FairnessWidget = styled.div`
  margin: 1rem 0;
  padding: 0.9rem;
  border-radius: 10px;
  border: 1px solid ${props => props.theme.border};
  background: ${props => props.theme.cardBg};
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
`;

export const FairnessHeaderRow = styled.div`
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: ${props => props.theme.text};
`;

export const FairnessBadge = styled.span`
  font-size: 0.85rem;
  font-weight: 700;
  padding: 0.25rem 0.6rem;
  border-radius: 999px;
  color: ${props => props.$status === 'Fair ✅' ? '#166534' : '#92400e'};
  background: ${props => props.$status === 'Fair ✅' ? 'rgba(34, 197, 94, 0.15)' : 'rgba(245, 158, 11, 0.18)'};
  border: 1px solid ${props => props.$status === 'Fair ✅' ? 'rgba(34, 197, 94, 0.35)' : 'rgba(245, 158, 11, 0.35)'};
`;

export const FairnessMeta = styled.div`
  font-size: 0.82rem;
  color: ${props => props.theme.textSecondary};
`;

export const FairnessRow = styled.div`
  display: flex;
  justify-content: space-between;
  gap: 0.6rem;
  font-size: 0.82rem;
  color: ${props => props.theme.text};

  span:last-child {
    text-align: right;
    color: ${props => props.theme.textSecondary};
  }
`;

export const RecommendationBox = styled.div`
  background: linear-gradient(135deg, rgba(255, 193, 7, 0.1) 0%, rgba(255, 152, 0, 0.1) 100%);
  border: 1px solid rgba(255, 193, 7, 0.3);
  border-radius: 12px;
  padding: 1rem;
  margin-bottom: 1rem;
  text-align: left;
  
  strong {
    color: #ff9800;
    display: block;
    margin-bottom: 0.5rem;
  }
  
  p {
    margin: 0;
    color: ${props => props.theme.text};
    line-height: 1.5;
    font-size: 0.9rem;
  }
`;

export const DiagnosisButton = styled.button`
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  width: 100%;
  padding: 1rem 2rem;
  background: ${props => props.$ready ? props.theme.success : props.theme.textSecondary};
  color: white;
  border: none;
  border-radius: 8px;
  font-size: 1rem;
  font-weight: 600;
  cursor: ${props => props.$ready ? 'pointer' : 'not-allowed'};
  transition: all 0.3s ease;
  
  &:hover:not(:disabled) {
    transform: translateY(-2px);
  }
`;

export const Spinner = styled.div`
  width: 20px;
  height: 20px;
  border: 2px solid ${props => props.theme.border};
  border-top-color: ${props => props.theme.success};
  border-radius: 50%;
  animation: spin 1s linear infinite;
  
  @keyframes spin {
    to { transform: rotate(360deg); }
  }
`;

export const WelcomeScreen = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 16px;
  padding: 3rem;
  text-align: center;
  color: ${props => props.theme.primary};
  
  h1 {
    margin: 1rem 0;
    font-size: 1.5rem;
  }
`;

export const CheckList = styled.div`
  margin-top: 2rem;
`;

export const CheckItem = styled.div`
  margin: 0.75rem 0;
  padding: 0.5rem;
  font-size: 0.9rem;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.05);
`;

export const ConversationArea = styled.div`
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
`;

export const MessageCard = styled.div`
  background: rgba(255, 255, 255, 0.05);
  border-radius: 12px;
  padding: 1.5rem;
`;

export const DoctorMessage = styled.div``;

export const MessageHeader = styled.div`
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 1rem;
  color: ${props => props.theme.success};
  
  h4 {
    margin: 0;
    flex: 1;
  }
`;

export const MessageContent = styled.div`
  line-height: 1.6;
  margin-bottom: 1rem;
  white-space: pre-wrap;
`;

export const AudioSection = styled.div`
  margin: 1rem 0;
`;

export const AudioLabel = styled.div`
  font-size: 0.9rem;
  font-weight: 600;
  color: ${props => props.theme.primary};
  margin-bottom: 0.5rem;
`;

export const ActionButtons = styled.div`
  display: flex;
  gap: 0.75rem;
  margin-top: 1rem;
`;

export const ActionButton = styled.button`
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem 1rem;
  background: ${props => props.theme.primary};
  color: white;
  border: none;
  border-radius: 20px;
  font-size: 0.8rem;
  cursor: pointer;
  transition: all 0.2s ease;
  
  &:hover {
    background: ${props => props.theme.primaryHover};
  }
`;

export const LoadingMessage = styled.div`
  display: flex;
  align-items: center;
  gap: 1rem;
  color: ${props => props.theme.primary};
  font-style: italic;
`;

export const ErrorMessage = styled.div`
  color: ${props => props.theme.error};
  background: rgba(245, 101, 101, 0.1);
  padding: 1rem;
  border-radius: 8px;
  border: 1px solid rgba(245, 101, 101, 0.3);
`;

export const Timestamp = styled.div`
  font-size: 0.7rem;
  color: ${props => props.theme.textSecondary};
`;

export const ResetButton = styled.button`
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  padding: 0.75rem 1.5rem;
  background: ${props => props.theme.danger};
  color: white;
  border: none;
  border-radius: 8px;
  font-size: 0.9rem;
  cursor: pointer;
  margin: 1rem auto;
  
  &:hover {
    background: #dc2626;
  }
`;
