import { FaTrash, FaCopy } from 'react-icons/fa'
import { Section, SectionDesc, SectionTitle } from '../../components/layout.styles.js'
import { ButtonGroup, SmallButton, Status, TextInputArea, TextInputBox, VitalSignsInput } from './styles.js'
import { copyToClipboard } from '../../lib/clipboard.js'

export function TextInput({ isGeneratingDiagnosis, setTextInput, setVitalSigns, t, textInput, theme, vitalSigns }) {
  return (
    <Section>
      <SectionTitle>{t.step1_text_title}</SectionTitle>
      <SectionDesc>{t.step1_text_desc}</SectionDesc>

      <TextInputArea>
        <TextInputBox
          value={textInput}
          onChange={(e) => setTextInput(e.target.value)}
          placeholder={t.text_input_placeholder}
          disabled={isGeneratingDiagnosis}
          rows={4}
        />

        <Status>
          {textInput ? (
            <span style={{color: theme.success}}>✅ {t.text_input_label} {textInput.length} characters</span>
          ) : (
            <span style={{color: theme.textSecondary}}>📝 {t.text_required}</span>
          )}
        </Status>

        {textInput && (
          <ButtonGroup>
            <SmallButton onClick={() => setTextInput('')}>
              <FaTrash /> Clear Text
            </SmallButton>
            <SmallButton onClick={() => copyToClipboard(textInput)}>
              <FaCopy /> Copy Text
            </SmallButton>
          </ButtonGroup>
        )}
      </TextInputArea>

      {/* Vital Signs Input - Optional */}
      <VitalSignsInput>
        <label>💊 Vital Signs (Optional):</label>
        <input
          type="text"
          value={vitalSigns}
          onChange={(e) => setVitalSigns(e.target.value)}
          placeholder="e.g., BP: 140/90, Heart Rate: 85 bpm, Temp: 101°F, Oxygen: 96%"
          disabled={isGeneratingDiagnosis}
        />
        <small>
          ℹ️ If available, include blood pressure, heart rate, temperature, oxygen saturation, etc.
        </small>
      </VitalSignsInput>
    </Section>
  );
}
