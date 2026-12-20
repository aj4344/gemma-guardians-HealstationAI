import styled from 'styled-components'
import { media } from '../styles/breakpoints'

export const RecommendationContainer = styled.div`
  background: ${props => props.theme.cardBg};
  border-radius: 20px;
  padding: 2rem;
  margin-top: 2rem;
  border: 1px solid ${props => props.theme.border};
  box-shadow: ${props => props.theme.shadow};
  
  ${media.md} {
    padding: 1.5rem;
    border-radius: 16px;
  }
  
  ${media.sm} {
    padding: 1.2rem;
    border-radius: 14px;
  }
  
  ${media.xs} {
    padding: 1rem;
    border-radius: 12px;
  }
`;

export const RecommendationHeader = styled.div`
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-bottom: 1.5rem;
  position: relative;
  
  h3 {
    color: ${props => props.theme.text};
    margin: 0;
    font-size: 1.5rem;
    flex: 1;
    
    ${media.md} {
      font-size: 1.3rem;
    }
    
    ${media.sm} {
      font-size: 1.2rem;
    }
    
    ${media.xs} {
      font-size: 1.1rem;
    }
  }
  
  .icon {
    font-size: 2rem;
    color: ${props => props.theme.primary};
    
    ${media.sm} {
      font-size: 1.8rem;
    }
    
    ${media.xs} {
      font-size: 1.6rem;
    }
  }
  
  .close-button {
    position: absolute;
    top: -10px;
    right: -10px;
    background: ${props => props.theme.primary};
    color: white;
    border: none;
    border-radius: 50%;
    width: 30px;
    height: 30px;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    font-size: 0.8rem;
    transition: all 0.3s ease;
    
    &:hover {
      background: ${props => props.theme.primaryHover || '#0056b3'};
      transform: scale(1.1);
    }
  }
`;

export const SpecialtyBadge = styled.div`
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  background: ${props => props.theme.primary};
  color: white;
  padding: 0.5rem 1rem;
  border-radius: 20px;
  font-size: 0.9rem;
  font-weight: 600;
  margin-bottom: 1rem;
`;

export const LoadingSpinner = styled.div`
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 3rem;
  color: ${props => props.theme.textSecondary};
  
  .spinner {
    width: 40px;
    height: 40px;
    border: 4px solid ${props => props.theme.border};
    border-top: 4px solid ${props => props.theme.primary};
    border-radius: 50%;
    animation: spin 1s linear infinite;
    margin-right: 1rem;
  }
  
  @keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
  }
`;

export const FacilityGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(350px, 1fr));
  gap: 1.5rem;
  margin-top: 1.5rem;
  
  ${media.md} {
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 1.2rem;
  }
  
  ${media.sm} {
    grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
    gap: 1rem;
  }
  
  ${media.xs} {
    grid-template-columns: 1fr;
    gap: 1rem;
  }
`;

export const FacilityCard = styled.div`
  background: ${props => props.theme.cardBg};
  border: 1px solid ${props => props.theme.border};
  border-radius: 15px;
  padding: 1.5rem;
  transition: all 0.3s ease;
  
  ${media.md} {
    padding: 1.2rem;
    border-radius: 12px;
  }
  
  ${media.sm} {
    padding: 1rem;
    border-radius: 10px;
  }
`;

export const FacilityHeader = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 1rem;
  margin-bottom: 1rem;
`;

export const FacilityIcon = styled.div`
  width: 60px;
  height: 60px;
  border-radius: 50%;
  background: ${props => props.theme.primary};
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 1.5rem;
  font-weight: bold;
  flex-shrink: 0;
`;

export const FacilityInfo = styled.div`
  flex: 1;
  
  h4 {
    margin: 0 0 0.5rem 0;
    color: ${props => props.theme.text};
    font-size: 1.2rem;
  }
  
  .specialty {
    color: ${props => props.theme.primary};
    font-size: 0.9rem;
    font-weight: 600;
    margin-bottom: 0.5rem;
  }
  
  .clinic {
    color: ${props => props.theme.textSecondary};
    font-size: 0.9rem;
  }
`;

export const ListNotice = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 0.6rem;
  margin: 1rem 0 0;
  padding: 0.8rem 1rem;
  border-radius: 10px;
  font-size: 0.9rem;
  line-height: 1.4;
  color: ${props => props.theme.text};
  border: 1px solid ${props => (props.$checked ? props.theme.primary : '#B45309')};
  background: ${props => (props.$checked ? 'transparent' : 'rgba(245, 158, 11, 0.12)')};

  svg {
    flex-shrink: 0;
    margin-top: 0.15rem;
  }

  .meta {
    display: block;
    margin-top: 0.25rem;
    color: ${props => props.theme.textSecondary};
    font-size: 0.82rem;
  }
`;

export const BadgeRow = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  margin-bottom: 0.9rem;

  .badge {
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    border: 1px solid ${props => props.theme.border};
    color: ${props => props.theme.textSecondary};
  }

  .badge.unchecked {
    border-color: #B45309;
    color: #B45309;
  }
`;

export const FacilityDetails = styled.div`
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  margin-bottom: 1rem;
  
  .detail-item {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    color: ${props => props.theme.textSecondary};
    font-size: 0.9rem;
    
    svg {
      color: ${props => props.theme.primary};
      width: 14px;
    }
  }
`;

export const FacilityActions = styled.div`
  display: flex;
  gap: 0.5rem;
  margin-top: 1rem;
  
  ${media.sm} {
    flex-direction: column;
    gap: 0.7rem;
  }
`;

export const ActionButton = styled.button`
  flex: 1;
  padding: 0.75rem;
  border: none;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.3s ease;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  
  &.primary {
    background: ${props => props.theme.primary};
    color: white;
    
    &:hover {
      background: ${props => props.theme.primaryHover};
    }
  }
  
  &.secondary {
    background: transparent;
    color: ${props => props.theme.primary};
    border: 1px solid ${props => props.theme.primary};
    
    &:hover {
      background: ${props => props.theme.primary};
      color: white;
    }
  }
  
  ${media.sm} {
    padding: 0.8rem;
    font-size: 0.85rem;
  }
  
  ${media.xs} {
    height: 44px; /* Minimum touch target size */
  }
`;

export const FilterSection = styled.div`
  display: flex;
  gap: 1rem;
  margin-bottom: 1.5rem;
  flex-wrap: wrap;
  
  ${media.sm} {
    gap: 0.8rem;
    justify-content: center;
  }
  
  ${media.xs} {
    gap: 0.6rem;
    flex-direction: row;
    justify-content: flex-start;
    overflow-x: auto;
    padding-bottom: 0.5rem;
    
    &::-webkit-scrollbar {
      height: 4px;
    }
    
    &::-webkit-scrollbar-track {
      background: ${props => props.theme.border};
      border-radius: 10px;
    }
    
    &::-webkit-scrollbar-thumb {
      background: ${props => props.theme.primary};
      border-radius: 10px;
    }
  }
`;

export const FilterButton = styled.button`
  padding: 0.5rem 1rem;
  border: 1px solid ${props => props.theme.border};
  border-radius: 20px;
  background: ${props => props.$active ? props.theme.primary : 'transparent'};
  color: ${props => props.$active ? 'white' : props.theme.textSecondary};
  font-size: 0.9rem;
  cursor: pointer;
  transition: all 0.3s ease;
  
  &:hover {
    background: ${props => props.theme.primary};
    color: white;
  }
  
  ${media.sm} {
    padding: 0.4rem 0.8rem;
    font-size: 0.85rem;
  }
  
  ${media.xs} {
    padding: 0.3rem 0.7rem;
    font-size: 0.8rem;
    flex-shrink: 0;
  }
`;

export const CitySearchContainer = styled.div`
  background: ${props => props.theme.cardBg};
  border: 2px solid ${props => props.theme.primary}20;
  border-radius: 15px;
  padding: 1.5rem;
  margin: 1rem 0;
  
  h4 {
    color: ${props => props.theme.text};
    margin: 0 0 1rem 0;
    display: flex;
    align-items: center;
    gap: 0.5rem;
  }
  
  ${media.md} {
    padding: 1.2rem;
    border-radius: 12px;
  }
  
  ${media.sm} {
    padding: 1rem;
    border-radius: 10px;
  }
  
  ${media.xs} {
    padding: 0.8rem;
    border-radius: 8px;
    
    h4 {
      font-size: 0.95rem;
      margin-bottom: 0.8rem;
    }
  }
`;

export const CitySearchForm = styled.div`
  display: flex;
  flex-direction: column;
  gap: 1rem;
  
  ${media.md} {
    flex-direction: row;
  }
  
  ${media.xs} {
    gap: 0.8rem;
  }
`;

export const CitySearchInput = styled.input`
  flex: 1;
  padding: 0.75rem;
  border: 1px solid ${props => props.theme.border};
  border-radius: 8px;
  background: ${props => props.theme.inputBg || props.theme.cardBg};
  color: ${props => props.theme.text};
  font-size: 0.9rem;
  
  &:focus {
    outline: none;
    border-color: ${props => props.theme.primary};
    box-shadow: 0 0 0 2px ${props => props.theme.primary}20;
  }
  
  &::placeholder {
    color: ${props => props.theme.textSecondary};
  }
`;

export const CitySearchButton = styled.button`
  background: ${props => props.theme.primary};
  color: white;
  border: none;
  padding: 0.75rem 1.5rem;
  border-radius: 8px;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.3s ease;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 0.5rem;
  
  &:hover {
    background: ${props => props.theme.primaryDark || props.theme.primary};
    transform: translateY(-1px);
  }
  
  &:disabled {
    background: ${props => props.theme.textSecondary};
    cursor: not-allowed;
    transform: none;
  }
  
  ${media.sm} {
    padding: 0.7rem 1.2rem;
    font-size: 0.85rem;
  }
  
  ${media.xs} {
    width: 100%;
    padding: 0.8rem 1rem;
  }
`;

export const EmptyState = styled.div`
  text-align: center;
  padding: 3rem;
  color: ${props => props.theme.textSecondary};
  
  .icon {
    font-size: 3rem;
    margin-bottom: 1rem;
    color: ${props => props.theme.primary};
  }
`;
