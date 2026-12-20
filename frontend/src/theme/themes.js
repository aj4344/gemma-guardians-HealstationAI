// Simple Themes
export const lightTheme = {
  background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
  cardBg: 'rgba(255, 255, 255, 0.95)',
  text: '#2d3748',
  textSecondary: '#4a5568',
  mutedBg: '#4a5568',
  // Text and borders use primary/success/error; a filled button with white text uses the Bg tokens. Every pair is
  // checked against WCAG 2.1 AA (4.5:1) by e2e/accessibility.spec.js in both themes.
  primary: '#2b6cb0',
  primaryHover: '#2c5282',
  primaryBg: '#2b6cb0',
  primaryBgHover: '#2c5282',
  success: '#276749',
  successBg: '#276749',
  error: '#c53030',
  danger: '#c53030',
  dangerBg: '#c53030',
  border: 'rgba(255, 255, 255, 0.2)',
  shadow: '0 8px 32px rgba(0, 0, 0, 0.1)'
};

export const darkTheme = {
  background: 'linear-gradient(135deg, #1a202c 0%, #2d3748 100%)',
  cardBg: 'rgba(45, 55, 72, 0.95)',
  text: '#f7fafc',
  textSecondary: '#a0aec0',
  mutedBg: '#4a5568',
  primary: '#90cdf4',
  primaryHover: '#63b3ed',
  primaryBg: '#2b6cb0',
  primaryBgHover: '#2c5282',
  success: '#68d391',
  successBg: '#276749',
  error: '#fc8181',
  danger: '#fc8181',
  dangerBg: '#c53030',
  border: 'rgba(255, 255, 255, 0.1)',
  shadow: '0 8px 32px rgba(0, 0, 0, 0.3)'
};
