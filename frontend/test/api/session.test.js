import { afterEach, describe, expect, it, vi } from 'vitest'
import * as auth from '../../src/api/auth.js'
import { authedFetch, onSessionEnded, setCsrfToken } from '../../src/api/session.js'
import { envelope, stubAxios } from '../http.js'

const http = stubAxios()

afterEach(() => setCsrfToken(null))

describe('the CSRF token', () => {
  it('is sent with every request that goes through axios once it is set, and not before', async () => {
    http.answer(() => ({ data: {} }))
    await auth.getMe('en')
    expect(http.last().headers['X-CSRF-Token']).toBeUndefined()
    setCsrfToken('tok-1')
    await auth.getMe('en')
    expect(http.last().headers['X-CSRF-Token']).toBe('tok-1')
    setCsrfToken(null)
    await auth.getMe('en')
    expect(http.last().headers['X-CSRF-Token']).toBeUndefined()
  })

  it('is sent with fetch requests too, and nothing is kept in browser storage', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetchMock)
    setCsrfToken('tok-2')
    await authedFetch('/api/v2/x', { headers: { A: 'b' } })
    expect(fetchMock.mock.calls[0][1].headers).toEqual({ A: 'b', 'X-CSRF-Token': 'tok-2' })
    expect(localStorage.length + sessionStorage.length).toBe(0)
  })
})

describe('an ended session', () => {
  it('is announced when any request is answered 401', async () => {
    const ended = vi.fn()
    const stop = onSessionEnded(ended)
    http.answer(() => envelope(401, 'UNAUTHORIZED', 'signed out'))
    await auth.getMe('en').catch(() => null)
    expect(ended).toHaveBeenCalledTimes(1)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })))
    await authedFetch('/api/v2/jobs/x/events')
    expect(ended).toHaveBeenCalledTimes(2)
    stop()
    await authedFetch('/api/v2/jobs/x/events')
    expect(ended).toHaveBeenCalledTimes(2)
  })

  it('is not announced when the password or PIN is simply wrong', async () => {
    const ended = vi.fn()
    onSessionEnded(ended)
    http.answer(() => envelope(401, 'INVALID_CREDENTIALS', 'wrong password'))
    await expect(auth.signIn('worker1', 'nope', 'en', 'offline')).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS' })
    await expect(auth.unlock('0000', 'en', 'offline')).rejects.toMatchObject({ code: 'INVALID_CREDENTIALS' })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })))
    await authedFetch('/api/v2/auth/login')
    expect(ended).not.toHaveBeenCalled()
  })
})

describe('signing in and out', () => {
  it('sign in and unlock with what the person typed', async () => {
    http.answer(() => ({ data: { csrf_token: 't' } }))
    expect((await auth.signIn('worker1', 'pw', 'hi', 'offline')).csrf_token).toBe('t')
    expect(http.last().url).toBe('/api/v2/auth/login')
    await auth.unlock('4821', 'hi', 'offline')
    expect(http.last().url).toBe('/api/v2/auth/unlock')
  })

  it('lock and sign out never fail the screen they are called from', async () => {
    http.answer(() => envelope(500, 'INTERNAL_ERROR', 'oops'))
    expect(await auth.lockDevice('en', 'offline')).toBeNull()
    expect(await auth.signOut('en', 'offline')).toBeNull()
  })
})
