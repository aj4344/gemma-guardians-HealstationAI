// FE-01: no source file may grow past MAX_LINES; split it into feature modules instead.
import fs from 'node:fs'
import path from 'node:path'

const MAX_LINES = 600
const root = new URL('../src', import.meta.url).pathname
const tooLong = []

const walk = (dir) => {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) walk(full)
    else if (/\.(jsx?|css)$/.test(entry.name)) {
      const lines = fs.readFileSync(full, 'utf8').split('\n').length
      if (lines > MAX_LINES) tooLong.push(`${path.relative(root, full)} (${lines} lines)`)
    }
  }
}
walk(root)

if (tooLong.length) {
  console.error(`Files over ${MAX_LINES} lines:\n  ${tooLong.join('\n  ')}`)
  process.exit(1)
}
console.log(`All source files are within ${MAX_LINES} lines.`)
