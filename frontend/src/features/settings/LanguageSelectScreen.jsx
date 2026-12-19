import { ThemeProvider } from 'styled-components'
import { FaStethoscope } from 'react-icons/fa'
import { GlobalStyle } from '../../theme/GlobalStyle.js'
import { Disclaimer, LanguageButton, LanguageButtons, LanguageCard, LanguageScreen, LanguageTitle, Logo } from './styles.js'
import { TRANSLATIONS } from '../../i18n/translations.js'
import { EmergencyButton } from '../../components/ui/EmergencyButton.jsx'

// Shown before a language is chosen, so it is deliberately in all three at once.
const APP_NAME = 'HealStation AI'
const SELECT_LANGUAGE_PROMPT = '🌐 Select Language / भाषा चुनें / भाषा निवडा'
const LANGUAGE_CHOICES = [
  { code: 'en', label: '🇬🇧 English' },
  { code: 'hi', label: '🇮🇳 हिंदी (Hindi)' },
  { code: 'mr', label: '🇮🇳 मराठी (Marathi)' },
]

export function LanguageSelectScreen({ handleLanguageSelect, language, theme }) {
  return (
    <ThemeProvider theme={theme}>
      <GlobalStyle />
      <LanguageScreen>
        <LanguageCard>
          <Logo>
            <FaStethoscope size={48} />
            <h1>{APP_NAME}</h1>
          </Logo>

          <LanguageTitle>{SELECT_LANGUAGE_PROMPT}</LanguageTitle>

          <LanguageButtons>
            {LANGUAGE_CHOICES.map(({ code, label }) => (
              <LanguageButton key={code} onClick={() => handleLanguageSelect(code)}>
                {label}
              </LanguageButton>
            ))}
          </LanguageButtons>

          {/* 🚨 Emergency Button - Quick access on language selection page */}
          <EmergencyButton 
            language={language} 
            showBanner={true} 
            showQuickActions={true}
          />

          <Disclaimer>
            {['en', 'hi', 'mr'].map((code) => (
              <p key={code} lang={code}>{TRANSLATIONS[code].disclaimer} {TRANSLATIONS[code].disclaimer_consult}</p>
            ))}
          </Disclaimer>
        </LanguageCard>
      </LanguageScreen>
    </ThemeProvider>
  );
}
