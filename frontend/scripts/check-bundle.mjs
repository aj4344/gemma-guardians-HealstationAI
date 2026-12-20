// FE-06: the JavaScript the first screen needs must stay small enough for a mid-range phone on local Wi-Fi.
// "Initial" means what dist/index.html loads up front: the entry script and its preloaded chunks. The number is the
// size as it is sent (gzip), because that is what crosses the network.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'

export const JS_BUDGET_BYTES = 250_000

const attribute = (tag, name) => new RegExp(`\\s${name}\\s*=\\s*["']([^"']+)["']`).exec(tag)?.[1]

/** The scripts and stylesheets that index.html asks for before anything is shown. */
export function initialAssets(html) {
  const scripts = []
  const styles = []
  for (const [tag] of html.matchAll(/<script\b[^>]*>/g)) {
    const src = attribute(tag, 'src')
    if (src && attribute(tag, 'type') === 'module') scripts.push(src)
  }
  for (const [tag] of html.matchAll(/<link\b[^>]*>/g)) {
    const rel = attribute(tag, 'rel')
    const href = attribute(tag, 'href')
    if (!href) continue
    if (rel === 'modulepreload') scripts.push(href)
    else if (rel === 'stylesheet') styles.push(href)
  }
  return { scripts: [...new Set(scripts)], styles: [...new Set(styles)] }
}

const gzipped = (dist, href) => {
  const file = path.join(dist, href.replace(/^\//, ''))
  return { file: href, bytes: gzipSync(fs.readFileSync(file), { level: 9 }).length }
}

export function measure(dist) {
  const { scripts, styles } = initialAssets(fs.readFileSync(path.join(dist, 'index.html'), 'utf8'))
  const js = scripts.map((href) => gzipped(dist, href))
  const css = styles.map((href) => gzipped(dist, href))
  const total = (items) => items.reduce((sum, item) => sum + item.bytes, 0)
  return { js, css, jsTotal: total(js), cssTotal: total(css) }
}

const kilobytes = (bytes) => `${(bytes / 1000).toFixed(1)} kB`

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const dist = fileURLToPath(new URL('../dist', import.meta.url))
  if (!fs.existsSync(path.join(dist, 'index.html'))) {
    console.error('dist/index.html not found: run "npm run build" first.')
    process.exit(1)
  }
  const result = measure(dist)
  if (result.js.length === 0) {
    console.error('index.html loads no script: the build is not what this check expects.')
    process.exit(1)
  }
  for (const item of [...result.js, ...result.css]) console.log(`  ${kilobytes(item.bytes).padStart(9)}  ${item.file}`)
  console.log(`Initial JavaScript: ${kilobytes(result.jsTotal)} gzip (budget ${kilobytes(JS_BUDGET_BYTES)}); CSS ${kilobytes(result.cssTotal)}.`)
  if (result.jsTotal > JS_BUDGET_BYTES) {
    console.error(`Over budget by ${kilobytes(result.jsTotal - JS_BUDGET_BYTES)}: load the heavy parts on demand (dynamic import) or drop a dependency.`)
    process.exit(1)
  }
}
