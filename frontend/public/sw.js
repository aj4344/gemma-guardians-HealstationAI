// The app shell (FE-04): the page and its scripts, styles and icons are kept on the device so the app opens with no
// network. That is ALL it keeps. Nothing under /api is ever read from or written to a cache (PRIV-07): a patient's
// symptoms, results and scans reach the browser only in memory, and ending the visit clears them.
//
// The test (test/pwa/shell.test.js) runs this very file against a fake cache and a fake network.

const SHELL = 'healstation-shell-v1'
const SHELL_PREFIX = 'healstation-shell-'
// The only paths this worker will ever store or serve. An allowlist, so a new route can never end up cached by accident.
const SHELL_PATHS = /^\/(?:$|index\.html$|manifest\.webmanifest$|favicon\.(?:ico|svg)$|icons\/[\w.-]+$|assets\/[\w.-]+$)/
const FIXED_FILES = ['/manifest.webmanifest', '/favicon.svg', '/favicon.ico', '/icons/icon-192.png', '/icons/icon-512.png', '/icons/icon-maskable-512.png']

/** Is this request one the shell may answer? Same origin, a GET, an allowed path, and no query string. */
function isShellRequest(request) {
  if (request.method !== 'GET') return false
  const url = new URL(request.url)
  return url.origin === self.location.origin && url.search === '' && SHELL_PATHS.test(url.pathname)
}

/** The hashed files in /assets that a page asks for. */
function assetsIn(html) {
  const found = new Set()
  for (const match of html.matchAll(/(?:src|href)=["'](\/assets\/[\w.-]+)["']/g)) found.add(match[1])
  return [...found]
}

/** A response that says it must not be kept is not kept, whatever the path. */
function mayStore(response) {
  return response.status === 200 && !/no-store/i.test(response.headers.get('Cache-Control') || '')
}

async function precache() {
  const cache = await caches.open(SHELL)
  const page = await fetch('/', { cache: 'reload' })
  if (!page.ok) throw new Error('the page could not be fetched')
  const html = await page.clone().text()
  await cache.put('/', page)
  // The page's own files are needed: without them the shell does not start, so a miss fails the install and it is retried.
  await Promise.all(assetsIn(html).map((path) => cache.add(path)))
  await Promise.all(FIXED_FILES.map((path) => cache.add(path).catch(() => undefined)))
}

/** After a page arrives from the network: keep it, fetch any new files it names, drop the files it no longer names. */
async function refresh(cache, page) {
  const html = await page.clone().text()
  await cache.put('/', page)
  const wanted = new Set(assetsIn(html))
  await Promise.all([...wanted].map(async (path) => ((await cache.match(path)) ? undefined : cache.add(path).catch(() => undefined))))
  for (const key of await cache.keys()) {
    const path = new URL(key.url).pathname
    if (path.startsWith('/assets/') && !wanted.has(path)) await cache.delete(key)
  }
}

async function openPage(event) {
  const cache = await caches.open(SHELL)
  try {
    const response = await fetch(event.request)
    if (mayStore(response)) event.waitUntil(refresh(cache, response.clone()).catch(() => undefined))
    return response
  } catch {
    // No network: the page kept from the last visit.
    return (await cache.match('/')) || Response.error()
  }
}

async function fileFor(request) {
  const cache = await caches.open(SHELL)
  const kept = await cache.match(request)
  if (kept) return kept
  const response = await fetch(request)
  if (mayStore(response)) await cache.put(request, response.clone())
  return response
}

self.addEventListener('install', (event) => {
  // API requests must never reach this worker: the browser is told to send them straight to the network (static
  // routing). That matters for one request in particular: the erase sent as the page closes (PRIV-07) is lost if a
  // worker has to be woken for it. A browser that cannot do this, or refuses the rule, does not get a worker at all:
  // the install fails and the app runs as it always did, only without an offline shell.
  if (typeof event.addRoutes !== 'function') {
    event.waitUntil(Promise.reject(new Error('this browser cannot keep the API away from the worker')))
    return
  }
  const routed = event.addRoutes({ condition: { urlPattern: { pathname: '/api/*' } }, source: 'network' })
  event.waitUntil(Promise.all([routed, precache()]).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) => Promise.all(names.filter((name) => name.startsWith(SHELL_PREFIX) && name !== SHELL).map((name) => caches.delete(name))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  // Not ours (the API above all): no respondWith, so the browser goes to the network exactly as if there were no worker.
  if (!isShellRequest(event.request)) return
  event.respondWith(event.request.mode === 'navigate' ? openPage(event) : fileFor(event.request))
})
