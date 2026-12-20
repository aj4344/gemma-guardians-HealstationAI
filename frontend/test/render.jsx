import { render } from '@testing-library/react'
import { ThemeProvider } from 'styled-components'
import { TRANSLATIONS } from '../src/i18n/translations.js'
import { lightTheme } from '../src/theme/themes.js'

export const translations = TRANSLATIONS
export const theme = lightTheme

const themed = (ui) => <ThemeProvider theme={lightTheme}>{ui}</ThemeProvider>

// Renders with the styled-components theme the app provides (also for re-renders, so the tree stays the same).
export const renderThemed = (ui) => {
  const result = render(themed(ui))
  return { ...result, rerender: (next) => result.rerender(themed(next)) }
}
