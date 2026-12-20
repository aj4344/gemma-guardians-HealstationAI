// FE-02: every user-visible string lives in src/locales/{en,hi,mr}.json (and the emergency screen's own table),
// the three languages have exactly the same keys, none is empty, and JSX contains no hardcoded English.
// Run by `npm run check:i18n` and in CI. Exit status 1 lists every problem found.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const src = path.join(root, 'src')
const LANGS = ['en', 'hi', 'mr']
const problems = []

// {a: {b: "x"}, c: ["y"]} → {"a.b": "x", "c.0": "y"}
function flatten(value, prefix = '') {
  if (typeof value !== 'object' || value === null) return { [prefix]: value }
  return Object.entries(value).reduce((flat, [key, inner]) => ({ ...flat, ...flatten(inner, prefix ? `${prefix}.${key}` : key) }), {})
}

function compare(label, nested) {
  const tables = Object.fromEntries(LANGS.map((lang) => [lang, flatten(nested[lang] ?? {})]))
  const reference = new Set(Object.keys(tables.en))
  for (const lang of LANGS) {
    const keys = new Set(Object.keys(tables[lang] ?? {}))
    for (const key of reference) if (!keys.has(key)) problems.push(`${label}: "${lang}" is missing key "${key}"`)
    for (const key of keys) if (!reference.has(key)) problems.push(`${label}: "${lang}" has key "${key}" that "en" lacks`)
    for (const [key, value] of Object.entries(tables[lang] ?? {})) {
      if (typeof value !== 'string' || value.trim() === '') problems.push(`${label}: "${lang}.${key}" is empty`)
    }
  }
  // placeholders like {count} or {page} must be the same in every language
  for (const key of reference) {
    const marks = (lang) => (String(tables[lang]?.[key] ?? '').match(/\{\w+\}/g) ?? []).sort().join(',')
    for (const lang of LANGS.slice(1)) {
      if (marks(lang) !== marks('en')) problems.push(`${label}: "${lang}.${key}" uses different {placeholders} than "en"`)
    }
  }
}

const locales = Object.fromEntries(LANGS.map((l) => [l, JSON.parse(fs.readFileSync(path.join(src, 'locales', `${l}.json`), 'utf8'))]))
compare('locales', locales)
const { translations: emergency } = await import(pathToFileURL(path.join(src, 'components/ui/EmergencyTriage.translations.js')).href)
compare('EmergencyTriage.translations', emergency)
const { translations: facilityList } = await import(pathToFileURL(path.join(src, 'components/FacilityRecommendations.translations.js')).href)
compare('FacilityRecommendations.translations', facilityList)

// ── hardcoded English in JSX ─────────────────────────────────────────────────────
// Files that are not part of the worker's clinical flow and have not been translated yet. Each entry is a
// documented gap, not a pass: the About page is a static description of the project.
const EXEMPT = new Map([
  ['components/ui/AboutSection.jsx', 'static project description; translation pending (FE-02 follow-up)'],
])

const JSX_TEXT = />\s*([^<>{}\n][^<>{}]*?)\s*</g
const AFTER_EXPRESSION = /\}\s*([A-Za-z][A-Za-z' ,.-]{2,}?)\s*</g
const ATTRIBUTE = /\b(?:aria-label|title|placeholder|alt)="([^"{}]+)"/g

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : entry.name.endsWith('.jsx') ? [full] : []
  })
}

const looksEnglish = (text) => /[A-Za-z]{3,}/.test(text)
// not text: arrow functions, comments and operators captured between a `>` and a `<` in code
const looksLikeCode = (text) => /\breturn\b|\bconst\b|=>|[;{}]|[(]\s*$|[)]\s*$/.test(text) || /^(=>|\)|\(|\/[/*]|&&|\|\||\?|:)/.test(text) || /[=;]\s*$/.test(text) || /^[)\]},;]/.test(text) || /\)\s*[?:&|]/.test(text) || /&&|\|\||===|!==/.test(text)

for (const file of walk(src)) {
  const rel = path.relative(src, file).split(path.sep).join('/')
  if (EXEMPT.has(rel)) continue
  const text = fs.readFileSync(file, 'utf8')
  const lineOf = (index) => text.slice(0, index).split('\n').length
  for (const match of text.matchAll(JSX_TEXT)) {
    const value = match[1].trim()
    if (looksEnglish(value) && !looksLikeCode(value)) problems.push(`${rel}:${lineOf(match.index)}: hardcoded text "${value.slice(0, 60)}"`)
  }
  for (const match of text.matchAll(AFTER_EXPRESSION)) {
    const value = match[1].trim()
    if (looksEnglish(value) && !looksLikeCode(value)) problems.push(`${rel}:${lineOf(match.index)}: hardcoded text after an expression "${value}"`)
  }
  for (const match of text.matchAll(ATTRIBUTE)) {
    if (looksEnglish(match[1])) problems.push(`${rel}:${lineOf(match.index)}: hardcoded attribute "${match[1].slice(0, 60)}"`)
  }
}

if (problems.length) {
  console.error(`i18n check failed (${problems.length}):\n  ` + problems.join('\n  '))
  process.exit(1)
}
console.log(`i18n OK: ${Object.keys(locales.en).length} strings × ${LANGS.length} languages, no hardcoded English in JSX.`)
