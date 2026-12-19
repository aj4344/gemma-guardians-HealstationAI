import styled from 'styled-components'

export const EndButton = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  width: 100%;
  min-height: 48px;
  margin-top: 0.75rem;
  padding: 0.6rem 1rem;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.error};
  background: transparent;
  color: ${(props) => props.theme.error};
  font: inherit;
  font-weight: 600;
  cursor: pointer;
`

export const Notice = styled.div`
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  z-index: 10000;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.75rem 1rem;
  background: #1e3a8a;
  color: #fff;

  button {
    min-height: 40px;
    padding: 0.25rem 1rem;
    border-radius: 6px;
    border: 1px solid #fff;
    background: transparent;
    color: #fff;
    font: inherit;
    cursor: pointer;
  }
`
