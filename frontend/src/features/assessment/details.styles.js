import styled from 'styled-components'

export const ActionsBox = styled.div`
  margin: 0.75rem 0;
  h5 {
    margin: 0 0 0.35rem;
    font-size: 0.95rem;
  }
  ol {
    margin: 0;
    padding-left: 1.6rem;
    line-height: 1.6;
    list-style: decimal;
  }
  li {
    list-style: decimal;
  }
`

export const CallLink = styled.a`
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 48px;
  padding: 0.6rem 1.2rem;
  margin: 0.5rem 0;
  border-radius: 10px;
  background: #c53030;
  color: #fff;
  font-weight: 700;
  text-decoration: none;
`

export const LabsBox = styled.div`
  margin: 0.75rem 0;
  overflow-x: auto;
  h5 {
    margin: 0 0 0.35rem;
    font-size: 0.95rem;
  }
  small {
    display: block;
    margin-bottom: 0.35rem;
    color: ${(p) => p.theme.textSecondary};
  }
`

export const LabsTable = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
  th,
  td {
    padding: 0.35rem 0.5rem;
    text-align: left;
    border-bottom: 1px solid rgba(128, 128, 128, 0.25);
  }
  tr[data-flag='critical'] td {
    background: rgba(197, 48, 48, 0.16);
    font-weight: 700;
  }
  tr[data-flag='high'] td,
  tr[data-flag='low'] td,
  tr[data-flag='abnormal'] td {
    background: rgba(221, 107, 32, 0.14);
  }
`

// Two sources that disagreed (FUS-04): shown beside the result, never instead of it.
export const ConflictBox = styled.div`
  margin: 0.75rem 0;
  padding: 0.6rem 0.9rem;
  border-left: 4px solid #b7791f;
  border-radius: 6px;
  background: rgba(183, 121, 31, 0.12);
  h5 {
    margin: 0 0 0.35rem;
    font-size: 0.95rem;
  }
  p {
    margin: 0.25rem 0;
    line-height: 1.5;
  }
`
