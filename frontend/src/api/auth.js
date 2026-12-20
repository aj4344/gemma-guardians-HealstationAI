// Sign-in, PIN unlock and the "who am I" check. Messages come back localized from the server.
import axios from 'axios'
import { apiUrl } from '../config'
import { toFailure } from './v2.js'

const AUTH = '/api/v2/auth'
const headersFor = (language) => ({ 'Accept-Language': language || 'en' })

export const getMe = async (language) => {
  const { data } = await axios.get(apiUrl(`${AUTH}/me`), { headers: headersFor(language), timeout: 10000 })
  return data
}

const post = async (path, body, language, fallback) => {
  try {
    const { data } = await axios.post(apiUrl(`${AUTH}/${path}`), body, { headers: headersFor(language), timeout: 20000 })
    return data
  } catch (error) {
    throw toFailure(error, fallback)
  }
}

export const signIn = (username, password, language, fallback) => post('login', { username, password }, language, fallback)
export const unlock = (pin, language, fallback) => post('unlock', { pin }, language, fallback)
export const lockDevice = (language, fallback) => post('lock', undefined, language, fallback).catch(() => null)
export const signOut = (language, fallback) => post('logout', undefined, language, fallback).catch(() => null)
