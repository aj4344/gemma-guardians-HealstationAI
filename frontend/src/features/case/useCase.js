import { useCallback, useEffect, useRef, useState } from 'react'
import { createCase, eraseCase } from '../../api/v2.js'

// One visit = one server-side case. The case is created lazily, when the first voice recording, file or
// assessment needs it, and erased when the visit ends. The id lives only in memory (PRIV-07): reloading
// the page ends the visit, and the case is erased on the way out.
export function useCase(language, networkMessage) {
  const [caseId, setCaseId] = useState(null)
  const caseIdRef = useRef(null)
  const creating = useRef(null)
  const visit = useRef(0) // bumped by endVisit so a case still being created cannot outlive its visit

  const ensureCase = useCallback(() => {
    if (caseIdRef.current) return Promise.resolve(caseIdRef.current)
    if (!creating.current) {
      const startedIn = visit.current
      creating.current = createCase(language, networkMessage)
        .then((id) => {
          if (startedIn !== visit.current) {
            eraseCase(id) // the visit ended while the case was being created
            throw new DOMException('Visit ended', 'AbortError')
          }
          caseIdRef.current = id
          setCaseId(id)
          return id
        })
        .finally(() => {
          creating.current = null
        })
    }
    return creating.current
  }, [language, networkMessage])

  const endVisit = useCallback(async () => {
    visit.current += 1
    const id = caseIdRef.current
    caseIdRef.current = null
    setCaseId(null)
    if (id) await eraseCase(id)
  }, [])

  // Closing or reloading the tab ends the visit too. `persisted` means the page is only going into the
  // back/forward cache and may come back, so it is left alone.
  useEffect(() => {
    const onPageHide = (event) => {
      if (event.persisted || !caseIdRef.current) return
      eraseCase(caseIdRef.current, { keepalive: true })
    }
    window.addEventListener('pagehide', onPageHide)
    return () => window.removeEventListener('pagehide', onPageHide)
  }, [])

  const currentCaseId = useCallback(() => caseIdRef.current, [])

  return { caseId, ensureCase, currentCaseId, endVisit }
}
