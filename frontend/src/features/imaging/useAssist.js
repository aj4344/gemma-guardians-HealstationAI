import { useEffect, useState } from 'react'
import { getAssist } from '../../api/v2.js'

const NONE = { enabled: false, label: '', pending: 0, items: [] }
const POLL_MS = 3000
const MAX_POLLS = 60

// The AI's observations on this visit's pictures. Looks again whenever the set of finished uploads changes
// (`readyKey`) and while pictures are still being read; shows nothing while the assist is off. Nothing is kept in the
// browser once the visit ends (PRIV-07).
export function useAssist({ caseId, readyKey, language }) {
  const [assist, setAssist] = useState(NONE)

  useEffect(() => {
    if (!caseId || !readyKey) {
      setAssist(NONE)
      return undefined
    }
    const controller = new AbortController()
    let timer = null
    let polls = 0
    const load = () =>
      getAssist(caseId, language, { signal: controller.signal }).then(
        (data) => {
          setAssist(data)
          if (data.pending > 0 && polls++ < MAX_POLLS) timer = setTimeout(load, POLL_MS)
        },
        () => {
          if (!controller.signal.aborted) setAssist(NONE)
        },
      )
    load()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [caseId, readyKey, language])

  return assist
}
