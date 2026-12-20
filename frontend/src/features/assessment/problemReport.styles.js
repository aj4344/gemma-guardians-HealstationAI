import styled from 'styled-components'

export const ReportBox = styled.section`
  margin: 0.75rem 0;
  label {
    display: block;
    margin: 0.6rem 0 0.2rem;
    font-weight: 600;
  }
  select,
  textarea {
    width: 100%;
    min-height: 48px;
    padding: 0.5rem 0.7rem;
    border-radius: 8px;
    border: 1px solid currentColor;
    background: transparent;
    color: inherit;
    font: inherit;
  }
  textarea {
    min-height: 5.5rem;
    resize: vertical;
  }
  p {
    margin: 0.4rem 0;
    line-height: 1.5;
  }
`

export const Warning = styled.p`
  padding: 0.5rem 0.75rem;
  border-left: 4px solid #b7791f;
  background: rgba(183, 121, 31, 0.12);
  border-radius: 6px;
`

export const Buttons = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
  margin-top: 0.75rem;
`

export const ReportButton = styled.button`
  min-height: 48px;
  padding: 0.5rem 1rem;
  border-radius: 10px;
  border: 1px solid currentColor;
  background: ${({ $primary }) => ($primary ? 'rgba(99, 179, 237, 0.25)' : 'transparent')};
  color: inherit;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
`
