// @vitest-environment node
// The app-shell worker (FE-04), run as it is shipped against a fake cache and a fake network.
// What matters most is what it must never do: keep anything from /api (PRIV-07).
import fs from 'node:fs'
import vm from 'node:vm'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'

const ORIGIN = 'http://app.test'
const SOURCE = fs.readFileSync(fileURLToPath(new URL('../../public/sw.js', import.meta.url)), 'utf8')
const PAGE = (assets) => `<html><head>${assets.map((a) => (a.endsWith('.css') ? `<link rel="stylesheet" href="${a}">` : `<script type="module" src="${a}"></script>`)).join('')}</head></html>`
const ABSOLUTE = (input) => new URL(typeof input === 'string' ? input : input.url, ORIGIN)

function worker({ files }) {
  const site = new Map(Object.entries(files)) // path -> { body, headers?, status? }
  const state = { offline: false, requested: [], howAsked: {} }
  const stores = new Map()
  const handlers = {}

  const net = async (input, init) => {
    const url = ABSOLUTE(input)
    state.requested.push(url.pathname + url.search)
    state.howAsked[url.pathname] = init
    if (state.offline) throw new TypeError('Failed to fetch')
    const file = site.get(url.pathname)
    if (!file) return new Response('missing', { status: 404 })
    return new Response(file.body, { status: file.status ?? 200, headers: file.headers ?? {} })
  }

  class FakeCache {
    entries = new Map()
    async match(request) {
      return this.entries.get(ABSOLUTE(request).href)?.clone()
    }
    async put(request, response) {
      this.entries.set(ABSOLUTE(request).href, response)
    }
    async add(request) {
      const response = await net(request)
      if (!response.ok) throw new TypeError(`bad status ${response.status}`)
      this.entries.set(ABSOLUTE(request).href, response)
    }
    async keys() {
      return [...this.entries.keys()].map((url) => ({ url }))
    }
    async delete(request) {
      return this.entries.delete(ABSOLUTE(request).href)
    }
  }

  const caches = {
    open: async (name) => (stores.has(name) ? stores.get(name) : stores.set(name, new FakeCache()).get(name)),
    keys: async () => [...stores.keys()],
    delete: async (name) => stores.delete(name),
  }
  const self = {
    location: { origin: ORIGIN },
    addEventListener: (type, fn) => (handlers[type] = fn),
    skipWaiting: vi.fn(),
    clients: { claim: vi.fn(async () => undefined) },
  }
  vm.runInNewContext(SOURCE, { self, caches, fetch: net, Response, URL, Set, Promise, Error, TypeError, Array })

  const api = {
    handlers,
    site,
    state,
    self,
    stores,
    cachedPaths: () => [...stores.values()].flatMap((cache) => [...cache.entries.keys()].map((href) => new URL(href).pathname)),
    async install() {
      const event = { addRoutes: async () => undefined, waitUntil: (promise) => (event.done = promise) }
      handlers.install(event)
      await event.done
    },
    async activate() {
      const event = { waitUntil: (promise) => (event.done = promise) }
      handlers.activate(event)
      await event.done
    },
    /** What the worker does with a request: the response it gives, or `null` when it leaves the request alone. */
    async fetch(path, { method = 'GET', mode = 'cors', origin = ORIGIN } = {}) {
      const event = { request: { url: `${origin}${path}`, method, mode }, pending: [], waitUntil: (promise) => event.pending.push(promise) }
      event.respondWith = (promise) => (event.answer = promise)
      handlers.fetch(event)
      const response = event.answer ? await event.answer : null
      await Promise.all(event.pending)
      return response
    },
  }
  return api
}

const SHELL_SITE = {
  '/': { body: PAGE(['/assets/index-AAA.js', '/assets/vendor-BBB.js', '/assets/index-CCC.css']) },
  '/assets/index-AAA.js': { body: 'entry' },
  '/assets/vendor-BBB.js': { body: 'vendor' },
  '/assets/index-CCC.css': { body: 'css' },
  '/manifest.webmanifest': { body: '{}' },
  '/favicon.svg': { body: '<svg/>' },
  '/icons/icon-192.png': { body: 'png' },
  '/api/v2/cases/abc': { body: '{"symptoms":"SENTINEL chest pain"}', headers: { 'Cache-Control': 'no-store' } },
  '/api/health': { body: '{}' }, // even an API answer without no-store must not be kept
}

describe('installing', () => {
  it('keeps the page, every file it names, and the icons', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    const kept = w.cachedPaths()
    expect(kept).toEqual(expect.arrayContaining(['/', '/assets/index-AAA.js', '/assets/vendor-BBB.js', '/assets/index-CCC.css', '/manifest.webmanifest', '/icons/icon-192.png']))
    expect(w.self.skipWaiting).toHaveBeenCalled()
  })

  it('fails, to be tried again, when a file the page needs cannot be fetched', async () => {
    const files = { ...SHELL_SITE }
    delete files['/assets/vendor-BBB.js']
    const w = worker({ files })
    await expect(w.install()).rejects.toThrow()
    expect(w.self.skipWaiting).not.toHaveBeenCalled()
  })

  it('still installs when an optional icon is missing', async () => {
    const files = { ...SHELL_SITE }
    delete files['/icons/icon-192.png']
    const w = worker({ files })
    await expect(w.install()).resolves.toBeUndefined()
  })

  const install = async (w, addRoutes) => {
    const event = { addRoutes, waitUntil: (promise) => (event.done = promise) }
    w.handlers.install(event)
    await event.done
  }

  it('routes every API request around the worker', async () => {
    const w = worker({ files: SHELL_SITE })
    const routes = []
    await install(w, async (rule) => routes.push(rule))
    expect(routes).toEqual([{ condition: { urlPattern: { pathname: '/api/*' } }, source: 'network' }])
    expect(w.self.skipWaiting).toHaveBeenCalled()
  })

  it('does not install in a browser that cannot route requests around it (PRIV-07: the erase sent as a page closes would be lost)', async () => {
    const w = worker({ files: SHELL_SITE })
    await expect(install(w, undefined)).rejects.toThrow(/cannot keep the API away/)
    expect(w.self.skipWaiting).not.toHaveBeenCalled()
    expect(w.cachedPaths()).toEqual([]) // and it did not even start keeping files
  })

  it('does not install when the browser refuses the routing rule', async () => {
    const w = worker({ files: SHELL_SITE })
    await expect(install(w, async () => Promise.reject(new TypeError('unsupported rule')))).rejects.toThrow()
    expect(w.self.skipWaiting).not.toHaveBeenCalled()
  })

  it('fetches the page from the network, not from the browser cache', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    expect(w.state.requested[0]).toBe('/')
    expect(w.state.howAsked['/']).toEqual({ cache: 'reload' }) // a stale copy in the browser's own cache would defeat the point
  })
})

describe('opening the app', () => {
  it('uses the network when there is one, and keeps what it got', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    w.site.set('/', { body: PAGE(['/assets/index-NEW.js', '/assets/vendor-BBB.js', '/assets/index-CCC.css']) })
    w.site.set('/assets/index-NEW.js', { body: 'new entry' })
    const response = await w.fetch('/', { mode: 'navigate' })
    expect(await response.text()).toContain('index-NEW.js')
    expect(w.cachedPaths()).toContain('/assets/index-NEW.js')
    expect(w.cachedPaths()).not.toContain('/assets/index-AAA.js') // no longer named by the page: dropped
    expect(w.cachedPaths()).toContain('/assets/vendor-BBB.js') // still named: kept
  })

  it('shows the kept page when there is no network', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    w.state.offline = true
    const response = await w.fetch('/', { mode: 'navigate' })
    expect(await response.text()).toContain('index-AAA.js')
  })

  it('has nothing to show on a device that never opened the app online', async () => {
    const w = worker({ files: SHELL_SITE })
    w.state.offline = true
    expect((await w.fetch('/', { mode: 'navigate' })).type).toBe('error')
  })

  it('serves the scripts and styles from the device', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    w.state.offline = true
    expect(await (await w.fetch('/assets/index-AAA.js')).text()).toBe('entry')
    expect(await (await w.fetch('/icons/icon-192.png')).text()).toBe('png')
  })

  it('stores a file it had to fetch, and not a failed fetch', async () => {
    const w = worker({ files: { ...SHELL_SITE, '/assets/lazy-1.js': { body: 'lazy' } } })
    await w.fetch('/assets/lazy-1.js')
    expect(w.cachedPaths()).toContain('/assets/lazy-1.js')
    const missing = await w.fetch('/assets/gone.js')
    expect(missing.status).toBe(404)
    expect(w.cachedPaths()).not.toContain('/assets/gone.js')
  })

  it('does not keep a response that says it must not be kept', async () => {
    const w = worker({ files: { '/assets/secret.js': { body: 'x', headers: { 'Cache-Control': 'private, no-store' } } } })
    await w.fetch('/assets/secret.js')
    expect(w.cachedPaths()).toEqual([])
  })
})

describe('what it never touches (PRIV-07)', () => {
  const NOT_THE_SHELL = [
    '/api/v2/cases/abc',
    '/api/v2/cases/abc/assessments/1/speech',
    '/api/audio/reply.wav',
    '/api/health',
    '/api',
    '/assets/../api/v2/cases/abc',
    '/sw.js',
    '/something-else',
    '/?symptoms=chest+pain',
    '/assets/app.js?case=abc',
  ]

  it.each(NOT_THE_SHELL)('leaves %s to the network, with nothing kept', async (path) => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    const before = w.cachedPaths().sort()
    expect(await w.fetch(path)).toBeNull() // no respondWith: the browser asks the network itself
    expect(await w.fetch(path, { mode: 'navigate' })).toBeNull()
    expect(w.cachedPaths().sort()).toEqual(before)
  })

  it('leaves anything but a GET alone, even on a shell path', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    for (const method of ['POST', 'PUT', 'DELETE', 'PATCH']) expect(await w.fetch('/', { method })).toBeNull()
  })

  it('leaves another site alone', async () => {
    const w = worker({ files: SHELL_SITE })
    expect(await w.fetch('/assets/index-AAA.js', { origin: 'https://elsewhere.test' })).toBeNull()
  })

  it('never holds a path outside the shell, whatever was asked for', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    w.state.offline = false
    for (const path of ['/', ...NOT_THE_SHELL, '/assets/index-AAA.js', '/icons/icon-192.png', '/manifest.webmanifest']) {
      await w.fetch(path)
      await w.fetch(path, { mode: 'navigate' })
    }
    const allowed = /^\/(?:$|index\.html$|manifest\.webmanifest$|favicon\.(?:ico|svg)$|icons\/[\w.-]+$|assets\/[\w.-]+$)/
    for (const path of w.cachedPaths()) expect(path, `${path} was kept`).toMatch(allowed)
    expect(w.cachedPaths().some((path) => path.startsWith('/api'))).toBe(false)
  })
})

describe('activating', () => {
  it('removes the shell of an older version and nobody else\'s cache, then takes over open pages', async () => {
    const w = worker({ files: SHELL_SITE })
    w.stores.set('healstation-shell-v0', {}) // an older version's cache
    w.stores.set('someone-elses-cache', {})
    await w.activate()
    expect([...w.stores.keys()].sort()).toEqual(['someone-elses-cache'])
    expect(w.self.clients.claim).toHaveBeenCalled()
  })

  it('keeps the current version', async () => {
    const w = worker({ files: SHELL_SITE })
    await w.install()
    await w.activate()
    expect(w.cachedPaths()).toContain('/')
  })
})
