import { useState } from 'react'

export function useIntake() {
  const [textInput, setTextInput] = useState('');
  const [vitalSigns, setVitalSigns] = useState('');

  // Ending the visit clears everything the worker typed, vital signs included (PRIV-07).
  const reset = () => {
    setTextInput('');
    setVitalSigns('');
  };

  return { textInput, setTextInput, vitalSigns, setVitalSigns, reset };
}
