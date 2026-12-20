import styled from 'styled-components'

export const Screen = styled.main`
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
  background: ${(props) => props.theme.background};
`

// A lock screen covers the app without unmounting it, so a visit in progress is still there after unlocking.
export const Overlay = styled(Screen)`
  position: fixed;
  inset: 0;
  z-index: 20000;
`

export const Card = styled.section`
  width: 100%;
  max-width: 420px;
  padding: 2rem 1.5rem;
  border-radius: 16px;
  background: ${(props) => props.theme.cardBg};
  color: ${(props) => props.theme.text};
  box-shadow: ${(props) => props.theme.shadow};

  h1 {
    margin: 0 0 1rem;
    font-size: 1.5rem;
  }
  p {
    margin: 0 0 1rem;
    line-height: 1.5;
  }
`

export const Field = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  margin-bottom: 1rem;

  label {
    font-weight: 600;
  }
  input {
    min-height: 48px;
    padding: 0.5rem 0.75rem;
    border-radius: 8px;
    border: 1px solid ${(props) => props.theme.textSecondary};
    background: transparent;
    color: inherit;
    font: inherit;
    font-size: 1.1rem;
  }
`

export const Submit = styled.button`
  width: 100%;
  min-height: 48px;
  border: 0;
  border-radius: 8px;
  background: ${(props) => props.theme.primaryBg};
  color: #fff;
  font: inherit;
  font-weight: 700;
  cursor: pointer;

  &:disabled {
    opacity: 0.6;
    cursor: wait;
  }
`

export const Problem = styled.p`
  padding: 0.6rem 0.75rem;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.error};
  color: ${(props) => props.theme.error};
`

export const EmergencyLine = styled.a`
  display: block;
  margin-top: 1.25rem;
  padding: 0.75rem;
  border-radius: 8px;
  background: #b91c1c;
  color: #fff;
  font-weight: 700;
  text-align: center;
  text-decoration: none;
`

export const Bar = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.75rem;
  padding: 0.35rem 1rem;
  font-size: 0.9rem;
  color: ${(props) => props.theme.text};

  button {
    min-height: 40px;
    padding: 0.25rem 0.9rem;
    border-radius: 6px;
    border: 1px solid ${(props) => props.theme.primary};
    background: transparent;
    color: ${(props) => props.theme.primary};
    font: inherit;
    cursor: pointer;
  }
`
