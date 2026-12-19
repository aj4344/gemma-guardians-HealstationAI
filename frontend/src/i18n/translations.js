// User-visible text lives in src/locales/{en,hi,mr}.json (FE-02). `npm run check:i18n` fails the build when the
// three files differ in their keys, when a value is empty, or when JSX contains hardcoded English.
import en from '../locales/en.json'
import hi from '../locales/hi.json'
import mr from '../locales/mr.json'

export const TRANSLATIONS = { en, hi, mr }
export const LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'hi', name: 'हिंदी' },
  { code: 'mr', name: 'मराठी' },
]
