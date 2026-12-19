import styled from 'styled-components'

const COLORS = { uploading: '#2563eb', processing: '#2563eb', ready: '#15803d', rejected: '#b91c1c', failed: '#b45309' }

export const FileStatus = styled.span`
  display: block;
  margin-top: 0.25rem;
  font-size: 0.8rem;
  font-weight: 600;
  color: ${(props) => COLORS[props.$state] || 'inherit'};
`

export const FileProblem = styled.span`
  display: block;
  margin-top: 0.25rem;
  font-size: 0.8rem;
  line-height: 1.35;
  color: ${(props) => (props.$advice ? '#b45309' : props.$info ? 'inherit' : '#b91c1c')};
  ${(props) => props.$info && 'opacity: 0.85; margin: 0.5rem 0 0;'}
`

export const RetryButton = styled.button`
  margin-top: 0.4rem;
  min-height: 36px;
  padding: 0.25rem 0.75rem;
  border-radius: 6px;
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  font: inherit;
  font-size: 0.8rem;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
`
