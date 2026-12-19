import { ThemeProvider } from 'styled-components'
import { FaStethoscope } from 'react-icons/fa'
import { GlobalStyle } from '../../theme/GlobalStyle.js'
import { Disclaimer, LanguageButton, LanguageButtons, LanguageCard, LanguageScreen, LanguageTitle, Logo } from './styles.js'
import { EmergencyButton } from '../../components/ui/EmergencyButton.jsx'

export function LanguageSelectScreen({ handleLanguageSelect, language, theme }) {
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <LanguageScreen>
        <LanguageCard>
          <Logo>
            <FaStethoscope size={48} />
            <h1>HealStation AI</h1>
          </Logo>

          <LanguageTitle>🌐 Select Language / भाषा चुनें / भाषा निवडा</LanguageTitle>

          <LanguageButtons>
            <LanguageButton onClick={() => handleLanguageSelect('en')}>
              🇬🇧 English
            </LanguageButton>
            <LanguageButton onClick={() => handleLanguageSelect('hi')}>
              🇮🇳 हिंदी (Hindi)
            </LanguageButton>
            <LanguageButton onClick={() => handleLanguageSelect('mr')}>
              🇮🇳 मराठी (Marathi)
            </LanguageButton>
          </LanguageButtons>

          {/* 🚨 Emergency Button - Quick access on language selection page */}
          <EmergencyButton 
            language={language} 
            showBanner={true} 
            showQuickActions={true}
          />

          <Disclaimer>
            ⚠️ This AI tool is for educational purposes only. Always consult a qualified healthcare professional.
          </Disclaimer>
        </LanguageCard>
      </LanguageScreen>
    </ThemeProvider>
  );
}
