import styled from 'styled-components'

export const ViewerCard = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1rem;
  border: 1px solid ${(props) => props.theme.border};
  border-radius: 8px;
  background: ${(props) => props.theme.cardBg};
`

export const ViewerHeading = styled.h3`
  margin: 0;
  font-size: 0.95rem;
  color: ${(props) => props.theme.text};
`

export const Frame = styled.div`
  display: flex;
  justify-content: center;
  background: #000;
  border-radius: 6px;
  overflow: hidden;

  img {
    display: block;
    width: 100%;
    max-width: 512px;
    height: auto;
    image-rendering: auto;
  }
`

export const Controls = styled.div`
  display: flex;
  align-items: center;
  gap: 0.5rem;

  input[type='range'] {
    flex: 1;
    min-height: 48px;
  }
`

export const StepButton = styled.button`
  min-width: 48px;
  min-height: 48px;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.border};
  background: transparent;
  color: ${(props) => props.theme.text};
  font-size: 1.1rem;
  cursor: pointer;

  &:disabled {
    opacity: 0.4;
    cursor: default;
  }
`

export const WindowRow = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  font-size: 0.85rem;
  color: ${(props) => props.theme.textSecondary};
`

export const WindowButton = styled.button`
  min-height: 48px;
  padding: 0 0.9rem;
  border-radius: 999px;
  border: 1px solid ${(props) => (props.$active ? props.theme.primary : props.theme.border)};
  background: ${(props) => (props.$active ? props.theme.primaryBg : 'transparent')};
  color: ${(props) => (props.$active ? '#fff' : props.theme.text)};
  font: inherit;
  cursor: pointer;
`

export const Caption = styled.p`
  margin: 0;
  font-size: 0.8rem;
  line-height: 1.4;
  color: ${(props) => (props.$warn ? '#b45309' : props.theme.textSecondary)};
`

export const DownloadLink = styled.a`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 48px;
  padding: 0 1rem;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.primary};
  color: ${(props) => props.theme.primary};
  font-weight: 600;
  text-decoration: none;
  align-self: flex-start;
`

// The AI's observations on a picture: set apart from everything the system knows for certain, and always labelled.
export const AssistBox = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  padding: 0.75rem;
  border: 1px dashed #b45309;
  border-radius: 8px;
  background: ${(props) => props.theme.cardBg};
`

export const AssistLabel = styled.strong`
  font-size: 0.85rem;
  color: #b45309;
`

export const AssistLine = styled.span`
  display: block;
  font-size: 0.9rem;
  color: ${(props) => props.theme.text};
`

export const AssistFlag = styled.span`
  display: inline-block;
  margin: 0 0.4rem 0.4rem 0;
  padding: 0.2rem 0.6rem;
  border-radius: 999px;
  font-size: 0.85rem;
  font-weight: 600;
  color: ${(props) => (props.$high ? '#991b1b' : '#92400e')};
  background: ${(props) => (props.$high ? '#fee2e2' : '#fef3c7')};
`
