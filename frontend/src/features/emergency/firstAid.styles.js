import styled from 'styled-components'

export const FirstAidBox = styled.section`
  margin: 0 0 1rem;
  padding: 1rem 1.25rem;
  border-radius: 12px;
  border: 2px solid #b45309;
  color: ${(props) => props.theme.text};
  text-align: left;

  h3 {
    margin: 0 0 0.25rem;
    font-size: 1.1rem;
  }
`

export const DraftNote = styled.p`
  margin: 0 0 0.75rem;
  font-size: 0.85rem;
  opacity: 0.85;
`

export const Guide = styled.details`
  margin: 0.5rem 0;
  padding: 0.25rem 0;

  summary {
    min-height: 48px;
    display: flex;
    align-items: center;
    font-weight: 700;
    cursor: pointer;
  }

  h4 {
    margin: 0.75rem 0 0.25rem;
    font-size: 0.95rem;
  }

  ol,
  ul {
    margin: 0;
    padding-left: 1.5rem;
    line-height: 1.55;
  }

  li + li {
    margin-top: 0.3rem;
  }
`

export const AllGuides = styled.details`
  margin-top: 0.5rem;
  border-top: 1px solid rgba(128, 128, 128, 0.4);

  > summary {
    min-height: 48px;
    display: flex;
    align-items: center;
    font-weight: 600;
    cursor: pointer;
  }
`
