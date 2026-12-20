/**
 * Registers the app-shell worker (public/sw.js, FE-04) so the app opens with no network.
 *
 * Only in a production build and only where the browser allows workers (a secure context: https or localhost). The
 * worker itself refuses to install in a browser that cannot keep API requests out of its way (see sw.js): a page that
 * a worker controls would otherwise lose the erase request it sends as it closes (PRIV-07).
 *
 * Never loud: a browser that refuses leaves the app working exactly as before.
 */
export async function registerShell({ nav = globalThis.navigator, secure = globalThis.isSecureContext, production = import.meta.env.PROD } = {}) {
  if (!production || !secure || !nav || !('serviceWorker' in nav)) return null
  try {
    return await nav.serviceWorker.register('/sw.js', { scope: '/' })
  } catch {
    return null
  }
}
