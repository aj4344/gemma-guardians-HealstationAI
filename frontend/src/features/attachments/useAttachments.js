import { useCallback, useEffect, useRef, useState } from 'react'
import { deleteAttachment, getAttachment, toFailure, uploadAttachment } from '../../api/v2.js'

export const MAX_FILES = 8
const POLL_MS = 800
const PROCESSING_TIMEOUT_MS = 3 * 60 * 1000

const newId = () => `f${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`
const isImage = (file) => file.type.startsWith('image/')
const isScan = (file) => /\.(dcm|dicom|zip)$/i.test(file.name) || /dicom|zip/i.test(file.type)
const sizeLabel = (file) => `${(file.size / 1024 / 1024).toFixed(2)} MB`

const wait = (ms, signal) =>
  new Promise((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => { clearTimeout(timer); resolve() }, { once: true })
  })

// Photos and documents for the visit (FE-03). Every file is streamed to the server one at a time; the card
// shows where it is (uploading → checking → reading → attached) and, when the server refuses it, the reason
// in the worker's language. The worker can retry or remove any file.
//   state: 'uploading' | 'processing' | 'ready' | 'rejected' | 'failed'
export function useAttachments({ language, t, ensureCase, currentCaseId }) {
  const [items, setItemsState] = useState([])
  const itemsRef = useRef([])
  const controllers = useRef(new Map())
  const queue = useRef([])
  const pumping = useRef(false)
  const langRef = useRef(language)
  langRef.current = language

  const setItems = useCallback((update) => {
    itemsRef.current = typeof update === 'function' ? update(itemsRef.current) : update
    setItemsState(itemsRef.current)
  }, [])
  const patch = useCallback(
    (id, changes) => setItems((all) => all.map((item) => (item.id === id ? { ...item, ...changes } : item))),
    [setItems],
  )

  const process = useCallback(
    async (id) => {
      const item = itemsRef.current.find((entry) => entry.id === id)
      if (!item) return
      const controller = new AbortController()
      controllers.current.set(id, controller)
      const { signal } = controller
      const language = langRef.current
      try {
        patch(id, { state: 'uploading', progress: 0, stage: null, code: null, message: null })
        const caseId = await ensureCase()
        const created = await uploadAttachment(caseId, item.file, language, t.network_error, {
          signal,
          onProgress: (fraction) => patch(id, { progress: fraction }),
        })
        patch(id, { attachmentId: created.attachment_id, state: 'processing', stage: created.stage, progress: 1 })

        const deadline = Date.now() + PROCESSING_TIMEOUT_MS
        let status = created
        while (status.stage !== 'READY' && status.stage !== 'REJECTED') {
          if (Date.now() > deadline) throw toFailure(null, t.upload_failed)
          await wait(POLL_MS, signal)
          if (signal.aborted) return
          status = await getAttachment(caseId, created.attachment_id, language, t.network_error, { signal })
          patch(id, { stage: status.stage })
        }
        if (status.stage === 'REJECTED') {
          patch(id, { state: 'rejected', code: status.reason_code, message: status.message_localized || t.upload_rejected })
        } else {
          patch(id, { state: 'ready', stage: 'READY', advice: status.quality_messages || [] })
        }
      } catch (error) {
        if (signal.aborted) return // removed or the visit ended: nothing to report
        const failure = toFailure(error, t.upload_failed)
        // A refusal the server made on purpose (too large, wrong type, …) is a rejection, not a glitch.
        const refused = failure.status && failure.status < 500 && failure.status !== 429 && failure.status !== 408
        patch(id, {
          state: refused ? 'rejected' : 'failed',
          code: failure.code,
          message: failure.message || t.upload_failed,
        })
      } finally {
        controllers.current.delete(id)
      }
    },
    [ensureCase, patch, t],
  )

  const pump = useCallback(async () => {
    if (pumping.current) return
    pumping.current = true
    try {
      while (queue.current.length) await process(queue.current.shift())
    } finally {
      pumping.current = false
    }
  }, [process])

  const enqueue = useCallback(
    (id) => {
      queue.current.push(id)
      pump()
    },
    [pump],
  )

  const addFiles = useCallback(
    (fileList) => {
      const files = Array.from(fileList || [])
      if (itemsRef.current.length + files.length > MAX_FILES) {
        alert(t.max_files_reached)
        return
      }
      const added = files.map((file) => ({
        id: newId(),
        file,
        name: file.name,
        size: sizeLabel(file),
        previewUrl: isImage(file) ? URL.createObjectURL(file) : null,
        isScan: isScan(file),
        state: 'uploading',
        progress: 0,
        stage: null,
        attachmentId: null,
        code: null,
        message: null,
        advice: [],
      }))
      setItems((all) => [...all, ...added])
      added.forEach((item) => enqueue(item.id))
    },
    [enqueue, setItems, t],
  )

  const releasePreview = (item) => item?.previewUrl && URL.revokeObjectURL(item.previewUrl)

  // Deletes the server's copy of one upload, when there is one and the visit is still open.
  const eraseOnServer = useCallback(
    (item) => {
      const caseId = currentCaseId()
      if (caseId && item.attachmentId) deleteAttachment(caseId, item.attachmentId)
    },
    [currentCaseId],
  )

  const removeItem = useCallback(
    (id) => {
      const item = itemsRef.current.find((entry) => entry.id === id)
      if (!item) return
      controllers.current.get(id)?.abort()
      queue.current = queue.current.filter((queued) => queued !== id)
      releasePreview(item)
      setItems((all) => all.filter((entry) => entry.id !== id))
      eraseOnServer(item)
    },
    [eraseOnServer, setItems],
  )

  const retryItem = useCallback(
    (id) => {
      const item = itemsRef.current.find((entry) => entry.id === id)
      if (!item) return
      // A refused or failed attempt may have left a record on the server: remove it, then upload afresh.
      eraseOnServer(item)
      patch(id, { attachmentId: null })
      enqueue(id)
    },
    [enqueue, eraseOnServer, patch],
  )

  // Ending the visit: stop everything in flight and let go of the previews. The server erases the files with the case.
  const reset = useCallback(() => {
    controllers.current.forEach((controller) => controller.abort())
    queue.current = []
    itemsRef.current.forEach(releasePreview)
    setItems([])
  }, [setItems])

  useEffect(() => () => itemsRef.current.forEach(releasePreview), [])

  const busy = items.some((item) => item.state === 'uploading' || item.state === 'processing')
  const readyCount = items.filter((item) => item.state === 'ready').length
  // Changes whenever the set of finished scans changes, so the viewer knows when to look again.
  const scanKey = items
    .filter((item) => item.state === 'ready' && item.isScan)
    .map((item) => item.attachmentId)
    .join(',')

  // Changes whenever the set of finished uploads changes: the AI's reading of pictures is looked up again.
  const readyKey = items
    .filter((item) => item.state === 'ready')
    .map((item) => item.attachmentId)
    .join(',')

  return { items, busy, readyCount, scanKey, readyKey, addFiles, removeItem, retryItem, reset }
}
