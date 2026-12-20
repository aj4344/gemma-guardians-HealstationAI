import styled from 'styled-components'

export const UploadArea = styled.div`
  display: flex;
  flex-direction: column;
  gap: 1rem;
`;

export const UploadZone = styled.div`
  input { display: none; }
  
  label {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.75rem;
    padding: 2rem;
    border: 2px dashed ${props => props.theme.border};
    border-radius: 8px;
    cursor: pointer;
    transition: all 0.3s ease;
    
    &:hover {
      border-color: ${props => props.theme.primary};
      background: rgba(255, 255, 255, 0.05);
    }
    
    span {
      font-weight: 600;
      color: ${props => props.theme.text};
    }
    
    small {
      color: ${props => props.theme.textSecondary};
    }
  }
`;

export const ErrorText = styled.div`
  text-align: center;
  padding: 0.75rem;
  background: rgba(245, 101, 101, 0.1);
  border: 1px solid rgba(245, 101, 101, 0.3);
  border-radius: 8px;
  font-size: 0.9rem;
  color: ${props => props.theme.error};
`;

export const FileGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 1rem;
`;

export const FileCard = styled.div`
  position: relative;
  background: ${props => props.theme.cardBg};
  border: 1px solid ${props => props.theme.border};
  border-radius: 8px;
  overflow: hidden;
`;

export const FilePreview = styled.div`
  height: 100px;
  display: flex;
  align-items: center;
  justify-content: center;
  
  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
`;

export const FileInfo = styled.div`
  padding: 0.75rem;
`;

export const FileName = styled.div`
  font-size: 0.8rem;
  font-weight: 500;
  margin-bottom: 0.25rem;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
`;

export const FileSize = styled.div`
  font-size: 0.7rem;
  color: ${props => props.theme.textSecondary};
`;

export const RemoveButton = styled.button`
  position: absolute;
  top: 8px;
  right: 8px;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: none;
  background: ${props => props.theme.dangerBg};
  color: white;
  cursor: pointer;
  font-size: 14px;
  
  &:hover {
    background: ${props => props.theme.dangerBg};
  }
`;
