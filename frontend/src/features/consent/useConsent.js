import { useCallback, useEffect, useRef, useState } from 'react'
import { getNotice, recordConsent } from '../../api/v2.js'

// The patient's agreement (PRIV-05). The worker reads the notice, ticks the box, and the agreement is sent
// to the server together with the first assessment of the visit. Nothing is kept in the browser: the tick
// lives in memory and goes when the visit ends.
export function useConsent({ language, t, enabled }) {
  const [notice, setNotice] = useState(null)
  const [noticeFailed, setNoticeFailed] = useState(false)
  const [agreed, setAgreed] = useState(false)
  const [needed, setNeeded] = useState(false) // the server asked for consent: the box is highlighted
  const recordedFor = useRef(null) // the case the agreement was recorded for

  const loadNotice = useCallback(() => {
    let cancelled = false
    getNotice(language, t.network_error)
      .then((loaded) => {
        if (cancelled) return
        setNotice(loaded)
        setNoticeFailed(false)
      })
      .catch(() => {
        if (!cancelled) setNoticeFailed(true) // an emergency still works without the notice
      })
    return () => {
      cancelled = true
    }
  }, [language, t.network_error])

  // No language yet means nobody has chosen one: there is nothing to ask for.
  useEffect(() => (enabled && language ? loadNotice() : undefined), [enabled, language, loadNotice])

  const toggle = useCallback((value) => {
    setAgreed(value)
    if (value) setNeeded(false)
  }, [])

  // Called before an assessment. Resolves with whether consent stands for this case; when it does not, the
  // assessment is still sent, because an emergency goes ahead and the server decides.
  const ensureRecorded = useCallback(
    async (caseId) => {
      if (!agreed || !notice) return false
      if (recordedFor.current === caseId) return true
      try {
        await recordConsent(caseId, { noticeVersion: notice.version, language }, t.network_error)
      } catch (failure) {
        if (failure.code === 'NOTICE_OUTDATED') {
          setAgreed(false) // the notice changed: it has to be read again
          loadNotice()
        }
        throw failure
      }
      recordedFor.current = caseId
      return true
    },
    [agreed, language, loadNotice, notice, t.network_error],
  )

  const reset = useCallback(() => {
    setAgreed(false)
    setNeeded(false)
    recordedFor.current = null
  }, [])

  return { notice, noticeFailed, agreed, needed, toggle, markNeeded: () => setNeeded(true), ensureRecorded, reset }
}
