import { useEffect, useRef } from 'react'

// Calls onIdle once the person has not touched the screen for `ms`. Only runs while `enabled`.
// A shared tablet must not keep one patient's details on screen for the next person (PRIV-07).
export function useIdleTimeout({ enabled, ms, onIdle }) {
  const callback = useRef(onIdle)
  callback.current = onIdle

  useEffect(() => {
    if (!enabled) return undefined
    let timer = setTimeout(() => callback.current(), ms)
    const poke = () => {
      clearTimeout(timer)
      timer = setTimeout(() => callback.current(), ms)
    }
    const events = ['pointerdown', 'keydown', 'touchstart', 'wheel']
    events.forEach((name) => window.addEventListener(name, poke, { passive: true }))
    return () => {
      clearTimeout(timer)
      events.forEach((name) => window.removeEventListener(name, poke))
    }
  }, [enabled, ms])
}
