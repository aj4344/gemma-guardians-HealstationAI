import { useEffect, useState } from 'react'
import { FaDownload } from 'react-icons/fa'
import { downloadExport, previewExport, toFailure } from '../../api/v2.js'
import { ExportButton, Preview } from './exportData.styles.js'

// "Download this patient's data" (PRIV-06). Nothing leaves the device by itself (INV-5): the worker sees what the
// file would contain, confirms, and only then does the server build it. Each download is audited on the server.
export function ExportData({ caseId, language, t }) {
  const [state, setState] = useState('idle') // idle | loading | preview | saving | saved
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')

  // A new patient starts from the beginning.
  useEffect(() => {
    setState('idle')
    setPreview(null)
    setError('')
  }, [caseId])

  const open = async () => {
    setState('loading')
    setError('')
    try {
      setPreview(await previewExport(caseId, language, t.network_error))
      setState('preview')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
      setState('idle')
    }
  }

  const save = async () => {
    setState('saving')
    try {
      const { blob, filename } = await downloadExport(caseId, language, t.network_error)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      link.click()
      URL.revokeObjectURL(url)
      setPreview(null)
      setState('saved')
    } catch (failure) {
      setError(toFailure(failure, t.network_error).message)
      setState('preview')
    }
  }

  if (!caseId) return null
  return (
    <>
      {(state === 'idle' || state === 'loading' || state === 'saved') && (
        <ExportButton type="button" onClick={open} disabled={state === 'loading'}>
          <FaDownload /> {t.export_button}
        </ExportButton>
      )}
      {state === 'preview' || state === 'saving' ? (
        <Preview data-testid="export-preview">
          <h3>{t.export_title}</h3>
          <ul>
            <li>
              {t.export_assessments}: {preview.contains.assessments}
            </li>
            <li>
              {t.export_attachments}: {preview.contains.attachments}
            </li>
            <li>
              {t.export_consents}: {preview.contains.consents}
            </li>
          </ul>
          <p>{t.export_not_included}</p>
          <div className="actions">
            <button type="button" onClick={save} disabled={state === 'saving'}>
              {t.export_download}
            </button>
            <button type="button" onClick={() => setState('idle')} disabled={state === 'saving'}>
              {t.export_cancel}
            </button>
          </div>
        </Preview>
      ) : null}
      {state === 'saved' && <p role="status">{t.export_saved}</p>}
      {error && <p role="alert">{error}</p>}
    </>
  )
}
