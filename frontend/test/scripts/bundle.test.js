import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { gzipSync } from 'node:zlib'
import { afterEach, describe, expect, it } from 'vitest'
import { initialAssets, JS_BUDGET_BYTES, measure } from '../../scripts/check-bundle.mjs'

const INDEX = `<!doctype html><html><head>
<script type="module" crossorigin src="/assets/index-AAA.js"></script>
<link rel="modulepreload" crossorigin href="/assets/vendor-BBB.js">
<link rel="stylesheet" crossorigin href="/assets/index-CCC.css">
<link rel="icon" href="/favicon.ico">
<script>window.inline = true</script>
</head><body><div id="root"></div></body></html>`

const made = []
function dist(files, html = INDEX) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'bundle-'))
  made.push(dir)
  fs.mkdirSync(path.join(dir, 'assets'))
  fs.writeFileSync(path.join(dir, 'index.html'), html)
  for (const [name, content] of Object.entries(files)) fs.writeFileSync(path.join(dir, 'assets', name), content)
  return dir
}
afterEach(() => made.splice(0).forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })))

describe('initialAssets', () => {
  it('lists the entry script, the preloaded chunks and the stylesheets, and nothing else', () => {
    expect(initialAssets(INDEX)).toEqual({
      scripts: ['/assets/index-AAA.js', '/assets/vendor-BBB.js'],
      styles: ['/assets/index-CCC.css'],
    })
  })

  it('reads attributes in any order and either kind of quote', () => {
    const html = `<link href='/a.js' rel='modulepreload'><script src="/b.js" type="module" defer></script>`
    expect(initialAssets(html).scripts).toEqual(['/b.js', '/a.js'])
  })

  it('counts a file once even if it is both preloaded and loaded', () => {
    const html = '<script type="module" src="/x.js"></script><link rel="modulepreload" href="/x.js">'
    expect(initialAssets(html).scripts).toEqual(['/x.js'])
  })

  it('ignores a classic script without a source', () => {
    expect(initialAssets('<script>1</script>').scripts).toEqual([])
  })
})

describe('measure', () => {
  it('adds up the gzipped size of the initial files, not their raw size', () => {
    const entry = 'const a = 1;\n'.repeat(5000)
    const vendor = 'x'.repeat(40_000)
    const result = measure(dist({ 'index-AAA.js': entry, 'vendor-BBB.js': vendor, 'index-CCC.css': 'a{}' }))
    expect(result.js.map((item) => item.file)).toEqual(['/assets/index-AAA.js', '/assets/vendor-BBB.js'])
    expect(result.jsTotal).toBe(gzipSync(entry, { level: 9 }).length + gzipSync(vendor, { level: 9 }).length)
    expect(result.jsTotal).toBeLessThan(entry.length + vendor.length)
    expect(result.cssTotal).toBeGreaterThan(0)
  })

  it('does not count a chunk that index.html does not ask for', () => {
    const result = measure(dist({ 'index-AAA.js': 'a', 'vendor-BBB.js': 'b', 'index-CCC.css': 'c', 'later-DDD.js': 'z'.repeat(1e6) }))
    expect(result.jsTotal).toBeLessThan(100)
  })

  it('fails when a file index.html names is missing, rather than counting it as nothing', () => {
    expect(() => measure(dist({ 'index-AAA.js': 'a' }))).toThrow()
  })
})

describe('the budget', () => {
  it('is the 250 kB of the PRD', () => {
    expect(JS_BUDGET_BYTES).toBe(250_000)
  })
})
