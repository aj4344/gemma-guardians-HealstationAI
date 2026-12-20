import { describe, expect, it, vi } from 'vitest'
import { registerShell } from '../../src/lib/pwa.js'

const nav = (register) => ({ serviceWorker: { register } })

describe('registerShell', () => {
  it('registers the worker at the root of a production build on a secure origin', async () => {
    const register = vi.fn(async () => ({ scope: '/' }))
    expect(await registerShell({ nav: nav(register), secure: true, production: true })).toEqual({ scope: '/' })
    expect(register).toHaveBeenCalledWith('/sw.js', { scope: '/' })
  })

  it.each([
    ['in development', { production: false, secure: true }],
    ['on an insecure origin', { production: true, secure: false }],
  ])('does nothing %s', async (_, flags) => {
    const register = vi.fn()
    expect(await registerShell({ nav: nav(register), ...flags })).toBeNull()
    expect(register).not.toHaveBeenCalled()
  })

  it('does nothing in a browser without workers', async () => {
    expect(await registerShell({ nav: {}, secure: true, production: true })).toBeNull()
    expect(await registerShell({ nav: undefined, secure: true, production: true })).toBeNull()
  })

  it('stays quiet when the browser refuses', async () => {
    const register = vi.fn(async () => {
      throw new Error('blocked')
    })
    expect(await registerShell({ nav: nav(register), secure: true, production: true })).toBeNull()
  })
})
