// The browser's side of signing in (IAM-02, IAM-04).
//
// The session itself is an HttpOnly cookie the page cannot read or forge. The only thing kept here is the CSRF
// token the server derived from it, in memory: every request that changes something sends it back as
// X-CSRF-Token, which a page on another site cannot do. Nothing is written to localStorage (PRIV-07).
// When any request is answered 401 the session has ended; whoever is listening (useSession) shows the
// sign-in or lock screen.
import axios from 'axios'

let csrfToken = null
const listeners = new Set()

// Sign-in and unlock answer 401 for a wrong password or PIN, which is not "the session ended".
const isCredentialCall = (url = '') => /\/api\/v2\/auth\/(login|unlock)(\?|$)/.test(String(url))

export const setCsrfToken = (token) => {
  csrfToken = token || null
  if (csrfToken) axios.defaults.headers.common['X-CSRF-Token'] = csrfToken
  else delete axios.defaults.headers.common['X-CSRF-Token']
}

export const onSessionEnded = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

const notifyEnded = () => listeners.forEach((listener) => listener())

axios.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401 && !isCredentialCall(error.config?.url)) notifyEnded()
    return Promise.reject(error)
  },
)

// fetch() with the CSRF header, and the same 401 handling as axios requests.
export const authedFetch = (url, options = {}) =>
  fetch(url, {
    ...options,
    headers: { ...(options.headers || {}), ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}) },
  }).then((response) => {
    if (response.status === 401 && !isCredentialCall(url)) notifyEnded()
    return response
  })
