import styled from 'styled-components'

export const ExportButton = styled.button`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  width: 100%;
  min-height: 48px;
  margin-top: 0.75rem;
  padding: 0.6rem 1rem;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.text};
  background: transparent;
  color: ${(props) => props.theme.text};
  font: inherit;
  font-weight: 600;
  cursor: pointer;
`

export const Preview = styled.div`
  margin-top: 0.75rem;
  padding: 1rem;
  border-radius: 8px;
  border: 1px solid rgba(128, 128, 128, 0.4);
  color: ${(props) => props.theme.text};
  text-align: left;

  h3 {
    margin: 0 0 0.5rem;
    font-size: 1rem;
  }
  ul {
    margin: 0 0 0.5rem;
    padding-left: 1.25rem;
  }
  p {
    margin: 0.5rem 0;
    font-size: 0.9rem;
    line-height: 1.5;
  }
  .actions {
    display: flex;
    gap: 0.75rem;
    margin-top: 0.75rem;
  }
  button {
    flex: 1;
    min-height: 48px;
    border-radius: 8px;
    border: 1px solid currentColor;
    background: transparent;
    color: inherit;
    font: inherit;
    cursor: pointer;
  }
`

export const DestinationField = styled.input`
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-height: 48px;
  margin-top: 0.25rem;
  padding: 0.5rem 0.75rem;
  border-radius: 8px;
  border: 1px solid ${(props) => props.theme.text};
  background: transparent;
  color: ${(props) => props.theme.text};
  font: inherit;
`
