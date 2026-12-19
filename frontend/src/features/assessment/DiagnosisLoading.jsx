import styled from 'styled-components'

// Professional Loading Animation Component
export const DiagnosisLoadingOverlay = styled.div`
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0, 0, 0, 0.8);
  backdrop-filter: blur(10px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
  color: white;
`;

export const LoadingContainer = styled.div`
  text-align: center;
  padding: 3rem;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 20px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
`;

export const LoadingSpinner = styled.div`
  width: 80px;
  height: 80px;
  border: 4px solid rgba(255, 255, 255, 0.1);
  border-top: 4px solid #4CAF50;
  border-radius: 50%;
  animation: spin 1s linear infinite;
  margin: 0 auto 2rem;
  
  @keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
  }
`;

export const LoadingText = styled.h2`
  font-size: 1.5rem;
  margin-bottom: 1rem;
  color: white;
`;

export const LoadingSubtext = styled.p`
  font-size: 1rem;
  color: rgba(255, 255, 255, 0.8);
  margin-bottom: 1rem;
`;

export const LoadingProgress = styled.div`
  width: 300px;
  height: 6px;
  background: rgba(255, 255, 255, 0.2);
  border-radius: 3px;
  margin: 1rem auto;
  overflow: hidden;
`;

export const LoadingProgressBar = styled.div`
  height: 100%;
  background: linear-gradient(90deg, #4CAF50, #81C784);
  border-radius: 3px;
  animation: progress 2s ease-in-out infinite;
  
  @keyframes progress {
    0% { width: 0%; }
    50% { width: 75%; }
    100% { width: 100%; }
  }
`;

export const LoadingSteps = styled.div`
  text-align: left;
  margin-top: 2rem;
`;

export const LoadingStep = styled.div`
  display: flex;
  align-items: center;
  margin: 0.5rem 0;
  color: ${props => props.$active ? '#4CAF50' : 'rgba(255, 255, 255, 0.6)'};
  
  .icon {
    margin-right: 1rem;
    width: 20px;
  }
`;

// Professional Loading Component
// `banner` is shown above the progress card: an emergency found by the safety rules must never sit hidden
// behind a spinner while the full assessment runs (INV-1).
export const DiagnosisLoading = ({ stage, message, banner = null }) => {
  const stages = [
    { id: 'analyzing', icon: '🧠', text: 'Analyzing symptoms and medical data...' },
    { id: 'generating', icon: '📝', text: 'Generating comprehensive diagnosis...' },
    { id: 'audio', icon: '🎵', text: 'Creating audio response...' },
    { id: 'finalizing', icon: '✅', text: 'Finalizing diagnosis...' }
  ];

  return (
    <DiagnosisLoadingOverlay>
      <div style={{ width: '100%', maxWidth: '640px', padding: '0 1rem', maxHeight: '100%', overflowY: 'auto' }}>
      {banner}
      <LoadingContainer>
        <LoadingSpinner />
        <LoadingText>🩺 AI Doctor is Working</LoadingText>
        <LoadingSubtext>{message}</LoadingSubtext>
        <LoadingProgress>
          <LoadingProgressBar />
        </LoadingProgress>
        <LoadingSteps>
          {stages.map((s, index) => (
            <LoadingStep key={s.id} $active={stages.findIndex(st => st.id === stage) >= index}>
              <span className="icon">{s.icon}</span>
              <span>{s.text}</span>
            </LoadingStep>
          ))}
        </LoadingSteps>
      </LoadingContainer>
      </div>
    </DiagnosisLoadingOverlay>
  );
};
