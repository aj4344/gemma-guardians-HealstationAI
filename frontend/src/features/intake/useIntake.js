import { useState } from 'react'

export function useIntake() {
  const [textInput, setTextInput] = useState('');
  const [vitalSigns, setVitalSigns] = useState('');

  // As before the split, ending the visit clears the typed text but not the vital-sign field.
  const reset = () => setTextInput('');

  return { textInput, setTextInput, vitalSigns, setVitalSigns, reset };
}
