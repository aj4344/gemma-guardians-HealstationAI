// Shared by the specs: the patient's agreement (PRIV-05) is ticked once the notice has been read to them.
export const agree = (page) =>
  page.getByRole('checkbox', { name: /read this notice|मैंने यह सूचना|मी ही सूचना/ }).check()

// What the browser keeps (PRIV-07). Since the app shell (FE-04) the device may hold the app's own static files in a
// cache, and nothing else: no patient data, no API response. `cachedOutsideShell` lists anything else that is cached.
export const SHELL_FILES = /^\/(?:$|index\.html$|manifest\.webmanifest$|favicon\.(?:ico|svg)$|icons\/[\w.-]+$|assets\/[\w.-]+$)/

export const storageSnapshot = (page) =>
  page.evaluate(
    async (shellSource) => {
      const shell = new RegExp(shellSource)
      const cached = []
      for (const name of await caches.keys()) {
        for (const request of await (await caches.open(name)).keys()) cached.push(new URL(request.url).pathname)
      }
      const workers = await navigator.serviceWorker.getRegistrations()
      return {
        local: Object.keys(localStorage),
        session: Object.keys(sessionStorage),
        databases: (await indexedDB.databases()).map((db) => db.name),
        cachedOutsideShell: cached.filter((path) => !shell.test(path)),
        otherWorkers: workers.filter((worker) => worker.scope !== `${location.origin}/`).length,
        cookies: document.cookie,
      }
    },
    SHELL_FILES.source,
  )
