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
            <span style={{color: theme.success}}>✅ {t.text_input_label} {t.characters_count.replace('{count}', textInput.length)}</span>
          ) : (
            <span style={{color: theme.textSecondary}}>📝 {t.text_required}</span>
          )}
        </Status>

        {textInput && (
          <ButtonGroup>
            <SmallButton onClick={() => setTextInput('')}>
              <FaTrash /> {t.clear_text}
            </SmallButton>
            <SmallButton onClick={() => copyToClipboard(textInput)}>
              <FaCopy /> {t.copy_text_button}
            </SmallButton>
          </ButtonGroup>
        )}
      </TextInputArea>

      {/* Vital Signs Input - Optional */}
      <VitalSignsInput>
        <label>{t.vitals_label}</label>
        <input
          type="text"
          value={vitalSigns}
          onChange={(e) => setVitalSigns(e.target.value)}
          placeholder={t.vitals_placeholder}
          disabled={isGeneratingDiagnosis}
        />
        <small>
          {t.vitals_hint}
        </small>
      </VitalSignsInput>
    </Section>
  );
}
