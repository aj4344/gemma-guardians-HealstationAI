import styled from 'styled-components'

export const ConsentBox = styled.div`
  text-align: left;
  margin-bottom: 1rem;
  padding: 1rem;
  border-radius: 12px;
  background: ${(props) => props.theme.cardBg};
  border: 2px solid ${(props) => (props.$needed ? '#c62828' : props.theme.border || 'rgba(128, 128, 128, 0.35)')};
  color: ${(props) => props.theme.text};

  h3 {
    margin: 0 0 0.5rem;
    font-size: 1rem;
  }
  p {
    margin: 0.25rem 0;
    line-height: 1.5;
    font-size: 0.9rem;
  }
`

export const Agree = styled.label`
  display: flex;
  gap: 0.75rem;
  align-items: flex-start;
  min-height: 48px;
  cursor: pointer;
  line-height: 1.5;

  input {
    flex: none;
    width: 28px;
    height: 28px;
    margin-top: 0.1rem;
  }
`

export const LinkButton = styled.button`
  background: none;
  border: none;
  padding: 0.75rem 0;
  min-height: 48px;
  color: inherit;
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
`

export const NoticeText = styled.div`
  margin: 0.5rem 0;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  background: rgba(128, 128, 128, 0.12);

  strong {
    display: block;
    margin-top: 0.5rem;
  }
`

export const Draft = styled.span`
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0 0.5rem;
  border-radius: 999px;
  font-size: 0.75rem;
  background: rgba(255, 152, 0, 0.2);
  color: #ef6c00;
`
