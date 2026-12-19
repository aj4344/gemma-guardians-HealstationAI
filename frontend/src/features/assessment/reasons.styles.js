import styled from 'styled-components'

export const ReasonsBox = styled.div`
  margin: 0.75rem 0;

  h5 {
    margin: 0 0 0.35rem;
    font-size: 0.95rem;
  }
`

export const ReasonItems = styled.ul`
  margin: 0;
  padding-left: 1.25rem;
  line-height: 1.5;

  li + li {
    margin-top: 0.35rem;
  }
`

export const SourceChip = styled.span`
  display: inline-block;
  margin: 0 0 0 0.4rem;
  padding: 0.05rem 0.5rem;
  border-radius: 999px;
  border: 1px solid currentColor;
  font-size: 0.75rem;
  line-height: 1.4;
  white-space: nowrap;
  opacity: 0.85;
`
