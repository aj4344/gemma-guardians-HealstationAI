import { FaStethoscope, FaGlobe, FaInfoCircle, FaHeart, FaSun, FaMoon } from 'react-icons/fa'
import { LANGUAGES } from '../../i18n/translations.js'
import { AboutButton, AyushmanButton, Header, HeaderControls, LanguageSelect, Logo, StatusBadge, ThemeButton } from './styles.js'

export function AppHeader({ apiStatus, isDarkMode, isOnline, language, setIsDarkMode, setLanguage, setShowAboutSection, setShowAyushmanCard, sttHealth, modelState, t }) {
  return (
    <Header>
      <Logo>
        <FaStethoscope size={32} />
        <div>
          <h1>{t.header}</h1>
          <p>{t.subheader}</p>
        </div>
      </Logo>

      <HeaderControls>
        <LanguageSelect>
          <FaGlobe />
          <select aria-label={t.language_label} value={language} onChange={(e) => setLanguage(e.target.value)}>
            {LANGUAGES.map(({ code, name }) => <option key={code} value={code}>{name}</option>)}
          </select>
        </LanguageSelect>

        <StatusBadge
          $connected={apiStatus === 'connected' && (modelState === 'ready' || modelState === null)}
          title={apiStatus !== 'connected' ? t.status_title_unreachable : modelState === 'ready' ? t.status_title_ready : t.status_title_rules_only}
        >
          {apiStatus === 'connected'
            ? (modelState === 'ready' || modelState === null
                ? (isOnline ? t.status_ai_ready : t.status_ai_ready_no_internet)
                : t.status_ai_model_offline)
            : apiStatus === 'checking' ? t.status_connecting : t.status_unreachable}
        </StatusBadge>

        <StatusBadge
          $connected={Boolean(sttHealth?.ready)}
          title={sttHealth?.ready ? t.stt_title_ready : sttHealth ? t.stt_title_unavailable : t.stt_title_checking}
        >
          {sttHealth === null ? t.stt_checking : sttHealth.ready ? t.stt_ready : t.stt_error}
        </StatusBadge>

        {/* Everything runs on this device; there is no cloud tier to choose (PRD non-goals). */}
        <StatusBadge $connected title={t.compute_title}>
          {t.compute_offline}
        </StatusBadge>

        <AboutButton onClick={() => setShowAboutSection(true)}>
          <FaInfoCircle /> {t.about_button}
        </AboutButton>

        <AyushmanButton onClick={() => setShowAyushmanCard(true)}>
          <FaHeart /> {t.ayushman_button}
        </AyushmanButton>

        <ThemeButton
          aria-label={isDarkMode ? t.theme_to_light : t.theme_to_dark}
          title={isDarkMode ? t.theme_to_light : t.theme_to_dark}
          onClick={() => setIsDarkMode(!isDarkMode)}
        >
          {isDarkMode ? <FaSun aria-hidden="true" /> : <FaMoon aria-hidden="true" />}
        </ThemeButton>
      </HeaderControls>
    </Header>
  );
}
