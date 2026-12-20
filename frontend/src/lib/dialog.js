import { useEffect, useRef } from 'react'

/**
 * What a dialog owes a keyboard and a screen reader (FE-05): focus moves into it when it opens, Escape closes it,
 * and focus goes back to what opened it. Put the returned ref on the dialog's container, with role="dialog",
 * aria-modal and tabIndex={-1}. A dialog that is always mounted passes `active` so that it only listens while open.
 */
export function useDialog(onClose, active = true) {
  const container = useRef(null)
  const close = useRef(onClose)
  close.current = onClose // the latest closer, without re-running the effect (which would take the focus again)

  useEffect(() => {
    if (!active) return undefined
    const opener = document.activeElement
    container.current?.focus()
    const onKey = (event) => {
      if (event.key === 'Escape') close.current?.()
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (opener instanceof HTMLElement && document.contains(opener)) opener.focus()
    }
  }, [active])

  return container
}
