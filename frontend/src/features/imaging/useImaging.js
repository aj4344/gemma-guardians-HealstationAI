import { useEffect, useState } from 'react'
import { listImaging } from '../../api/v2.js'

// The de-identified series of this visit. Looks again whenever the set of finished scans changes (`scanKey`),
// and shows nothing once the visit has ended: nothing is kept in the browser (PRIV-07).
export function useImaging({ caseId, scanKey, language }) {
  const [series, setSeries] = useState([])

  useEffect(() => {
    if (!caseId || !scanKey) {
      setSeries([])
      return undefined
    }
    const controller = new AbortController()
    listImaging(caseId, language, { signal: controller.signal }).then(
      (data) => setSeries(data.series || []),
      () => {
        if (!controller.signal.aborted) setSeries([])
      },
    )
    return () => controller.abort()
  }, [caseId, scanKey, language])

  return series
}
