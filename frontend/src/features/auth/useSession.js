import { useCallback, useEffect, useRef, useState } from 'react'
import { getMe, lockDevice, signIn as apiSignIn, signOut as apiSignOut, unlock as apiUnlock } from '../../api/auth.js'
import { onSessionEnded, setCsrfToken } from '../../api/session.js'

// Who is using this screen: nobody has to be (a single device without a PIN), or a signed-in account (a PHC hub),
// or the owner of a PIN-locked device. `status` is what the app should show:
//   loading · signin (hub, not signed in) · locked (PIN lock on) · admin (signed in as admin) · ready
export function useSession({ language, t, onEnded }) {
  const [info, setInfo] = useState({ status: 'loading', user: null, pinLock: false, idleSeconds: 900, expired: false })
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState(null)
  const ended = useRef(onEnded)
  ended.current = onEnded
  const refreshing = useRef(false)
  const active = useRef(false)

  const refresh = useCallback(
    async ({ expired = false } = {}) => {
      if (refreshing.current) return
      refreshing.current = true
      try {
        const me = await getMe(language)
        setCsrfToken(me.csrf_token)
        let status = 'ready'
        if (!me.authenticated) status = me.login_required ? 'signin' : 'locked'
        else if (me.user?.role === 'admin') status = 'admin'
        setInfo((previous) => {
          // A hub session that ended must not leave the last patient's data on screen for the next person.
          if (status === 'signin' && previous.status !== 'signin') ended.current?.()
          return { status, user: me.user, pinLock: me.pin_lock, idleSeconds: me.idle_timeout_s, expired }
        })
      } catch {
        // The server cannot be reached: leave the app to show its own "offline" state.
        setInfo((previous) => (previous.status === 'loading' ? { ...previous, status: 'ready' } : previous))
      } finally {
        refreshing.current = false
      }
    },
    [language],
  )

  useEffect(() => {
    refresh()
    return onSessionEnded(() => refresh({ expired: true }))
  }, [refresh])

  // While the person is working, tell the server so an active session is not ended as idle.
  const signedIn = info.status === 'ready' || info.status === 'admin'
  const watched = signedIn && (info.pinLock || info.user?.role !== 'local')
  useEffect(() => {
    if (!watched) return undefined
    const mark = () => {
      active.current = true
    }
    const events = ['pointerdown', 'keydown', 'touchstart']
    events.forEach((name) => window.addEventListener(name, mark, { passive: true }))
    const every = Math.max(15, Math.min(120, Math.floor(info.idleSeconds / 3))) * 1000
    const timer = setInterval(() => {
      if (!active.current) return
      active.current = false
      getMe(language).catch(() => {})
    }, every)
    return () => {
      clearInterval(timer)
      events.forEach((name) => window.removeEventListener(name, mark))
    }
  }, [watched, info.idleSeconds, language])

  const attempt = useCallback(
    async (call) => {
      setBusy(true)
      setFailure(null)
      try {
        const reply = await call()
        setCsrfToken(reply.csrf_token)
        await refresh()
        return true
      } catch (error) {
        setFailure(error)
        return false
      } finally {
        setBusy(false)
      }
    },
    [refresh],
  )

  const signIn = useCallback(
    (username, password) => attempt(() => apiSignIn(username, password, language, t.network_error)),
    [attempt, language, t.network_error],
  )
  const unlock = useCallback((pin) => attempt(() => apiUnlock(pin, language, t.network_error)), [attempt, language, t.network_error])

  const lock = useCallback(async () => {
    await lockDevice(language, t.network_error)
    setCsrfToken(null)
    await refresh()
  }, [language, refresh, t.network_error])

  const signOut = useCallback(async () => {
    await apiSignOut(language, t.network_error)
    setCsrfToken(null)
    await refresh()
  }, [language, refresh, t.network_error])

  return { ...info, busy, failure, signIn, unlock, lock, signOut }
}
