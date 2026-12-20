import { useEffect, useState } from 'react'
import { FaFilePdf } from 'react-icons/fa'
import { downloadReferral, previewReferral, toFailure } from '../../api/v2.js'
import { DestinationField, ExportButton, Preview } from './exportData.styles.js'

// "Referral slip" (CASE-03): a printable PDF for the clinician who receives the patient. As with every export
// (INV-5, PRIV-08) the worker first sees what it will hold, then confirms; each slip is audited on the server.
export function ReferralSlip({ caseId, language, t }) {
  const [state, setState] = useState('idle') // idle | loading | preview | saving | saved
  const [preview, setPreview] = useState(null)
  const [destination, setDestination] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    setState('idle')
    setPreview(null)
    setDestination('')
    setError('')
  }, [caseId])

  const open = async () => {
    setState('loading')
    setError('')
    try {
      setPreview(await previewReferral(caseId, language, t.network_error))
      setState('preview')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
      setState('idle')
    }
  }

  const save = async () => {
    setState('saving')
    try {
      const { blob, filename } = await downloadReferral(caseId, language, destination, t.network_error)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      link.click()
      URL.revokeObjectURL(url)
      setPreview(null)
      setDestination('')
      setState('saved')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
      setState('preview')
    }
  }

  if (!caseId) return null
  const busy = state === 'saving'
  return (
    <>
      {(state === 'idle' || state === 'loading' || state === 'saved') && (
        <ExportButton type="button" onClick={open} disabled={state === 'loading'}>
          <FaFilePdf /> {t.referral_button}
        </ExportButton>
      )}
      {state === 'preview' || busy ? (
        <Preview data-testid="referral-preview">
          <h3>{t.referral_title}</h3>
          <ul>
            <li>
              {t.referral_reasons}: {preview.contains.reasons}
            </li>
            <li>
              {t.referral_actions}: {preview.contains.actions}
            </li>
            <li>
              {t.referral_vitals}: {preview.contains.vital_signs}
            </li>
            <li>
              {t.referral_labs}: {preview.contains.abnormal_lab_values}
            </li>
            <li>
              {t.referral_images}: {preview.contains.scan_images}
            </li>
          </ul>
          {!preview.complete && <p role="note">{t.referral_unfinished}</p>}
          <p>{t.referral_left_out}</p>
          <label>
            {t.referral_destination}
            <DestinationField
              type="text"
              maxLength={120}
              value={destination}
              onChange={(event) => setDestination(event.target.value)}
              disabled={busy}
            />
          </label>
          <div className="actions">
            <button type="button" onClick={save} disabled={busy}>
              {t.referral_make}
            </button>
            <button type="button" onClick={() => setState('idle')} disabled={busy}>
              {t.export_cancel}
            </button>
          </div>
        </Preview>
      ) : null}
      {state === 'saved' && <p role="status">{t.referral_saved}</p>}
      {error && <p role="alert">{error}</p>}
    </>
  )
}
