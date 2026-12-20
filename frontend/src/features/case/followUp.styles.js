import styled from 'styled-components'

export const FollowUpBox = styled.section`
  margin-top: 0.75rem;
  padding: 1rem;
  border-radius: 8px;
  border: 1px solid rgba(128, 128, 128, 0.4);
  color: ${(props) => props.theme.text};
  text-align: left;

  h3 {
    margin: 0 0 0.25rem;
    font-size: 1rem;
  }

  p {
    margin: 0 0 0.5rem;
    font-size: 0.9rem;
    line-height: 1.5;
  }
`

export const Row = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  margin: 0.5rem 0;

  label {
    font-weight: 600;
  }

  input[type='date'] {
    min-height: 48px;
    padding: 0 0.5rem;
    border-radius: 8px;
    border: 1px solid rgba(128, 128, 128, 0.6);
    background: transparent;
    color: inherit;
    font: inherit;
  }
`

export const SmallButton = styled.button`
  min-height: 48px;
  padding: 0.4rem 0.9rem;
  border-radius: 8px;
  border: 1px solid currentColor;
  background: transparent;
  color: ${(props) => (props.$danger ? props.theme.error : props.theme.text)};
  font: inherit;
  font-weight: 600;
  cursor: pointer;

  &:disabled {
    opacity: 0.5;
    cursor: default;
  }
`

export const Problem = styled.p`
  color: ${(props) => props.theme.error};
  font-weight: 600;
`

export const DueItem = styled.li`
  list-style: none;
  margin: 0.75rem 0;
  padding: 0.75rem;
  border-radius: 8px;
  border: 1px solid ${(props) => (props.$overdue ? props.theme.error : 'rgba(128, 128, 128, 0.4)')};

  strong {
    font-size: 1rem;
  }

  small {
    display: block;
    margin-top: 0.15rem;
    opacity: 0.85;
  }
`
