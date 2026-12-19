import { FaStethoscope, FaGlobe, FaInfoCircle, FaHeart, FaSun, FaMoon } from 'react-icons/fa'
import { AboutButton, AyushmanButton, Header, HeaderControls, LanguageSelect, Logo, StatusBadge, ThemeButton } from './styles.js'

export function AppHeader({ apiStatus, computeMode, isDarkMode, isOnline, language, setComputeMode, setIsDarkMode, setLanguage, setShowAboutSection, setShowAyushmanCard, sttHealth, modelState, t }) {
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
          <select value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="en">English</option>
            <option value="hi">हिंदी</option>
            <option value="mr">मराठी</option>
          </select>
        </LanguageSelect>

        <StatusBadge
          $connected={apiStatus === 'connected' && (modelState === 'ready' || modelState === null)}
          title={apiStatus !== 'connected' ? 'Cannot reach the local AI server' : modelState === 'ready' ? 'Local AI server connected' : 'The safety rules work, but the AI model is not available'}
        >
          {apiStatus === 'connected'
            ? (modelState === 'ready' || modelState === null
                ? (isOnline ? '🟢 Local AI ready' : '🟢 Local AI ready (no internet)')
                : '🟡 AI model offline — safety rules only')
            : apiStatus === 'checking' ? '⏳ Connecting...' : '🔴 AI server unreachable'}
        </StatusBadge>

        <StatusBadge
          $connected={Boolean(sttHealth?.ready)}
          title={sttHealth?.ready ? 'Offline speech-to-text ready' : sttHealth ? 'Speech-to-text is not available: type the symptoms instead' : 'Checking STT...'}
        >
          {sttHealth === null
            ? '🎙️ STT...'
            : sttHealth.ready
            ? `🎙️ STT: Offline`
            : `🎙️ STT Error`}
        </StatusBadge>

        {/* Compute Mode Toggle */}
        <select
          id="compute-mode-select"
          value={computeMode}
          onChange={(e) => setComputeMode(e.target.value)}
          title="Choose compute tier for AI diagnosis"
          style={{
            background: computeMode === 'offline'
              ? 'linear-gradient(135deg, #1a1a2e 0%, #16213e 100%)'
              : computeMode === 'online'
              ? 'linear-gradient(135deg, #0f3460 0%, #533483 100%)'
              : 'linear-gradient(135deg, #2d5016 0%, #1a3a0a 100%)',
            color: '#e0e0e0',
            border: '1px solid rgba(255,255,255,0.25)',
            borderRadius: '8px',
            padding: '6px 10px',
            fontSize: '13px',
            fontWeight: '600',
            cursor: 'pointer',
            outline: 'none',
            letterSpacing: '0.3px',
          }}
        >
          {/* <option value="auto">⚡ Auto (Gemma → Cloud)</option> */}
          <option value="offline">🔒 Offline (Gemma 4 )</option>
          {/* <option value="online">☁️ Online (Cloud Tier)</option> */}
        </select>

        <AboutButton onClick={() => setShowAboutSection(true)}>
          <FaInfoCircle /> About
        </AboutButton>

        <AyushmanButton onClick={() => setShowAyushmanCard(true)}>
          <FaHeart /> {t.ayushman_button}
        </AyushmanButton>

        <ThemeButton onClick={() => setIsDarkMode(!isDarkMode)}>
          {isDarkMode ? <FaSun /> : <FaMoon />}
        </ThemeButton>
      </HeaderControls>
    </Header>
  );
}
