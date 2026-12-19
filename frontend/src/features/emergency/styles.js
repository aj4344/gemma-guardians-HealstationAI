import styled from 'styled-components'

export const Banner = styled.div`
  background: #b91c1c;
  color: #fff;
  border-radius: 12px;
  padding: 1rem 1.25rem;
  margin: 0 0 1rem;
  box-shadow: 0 4px 18px rgba(185, 28, 28, 0.35);

  h3 {
    margin: 0 0 0.5rem;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 1.15rem;
  }
`

export const BannerReasons = styled.ul`
  margin: 0 0 0.5rem;
  padding-left: 1.25rem;
  line-height: 1.5;
`

export const BannerActions = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.75rem;

  small {
    opacity: 0.9;
  }
`

export const CallButton = styled.a`
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  min-height: 48px;
  padding: 0.6rem 1.25rem;
  border-radius: 8px;
  background: #fff;
  color: #b91c1c;
  font-weight: 700;
  text-decoration: none;
`
