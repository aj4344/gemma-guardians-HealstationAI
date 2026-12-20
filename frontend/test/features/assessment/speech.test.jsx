import { act, fireEvent, renderHook, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SpokenReply } from '../../../src/features/assessment/SpokenReply.jsx'
import { useDeviceVoice } from '../../../src/features/assessment/useDeviceVoice.js'
import { renderThemed, translations } from '../../render.jsx'

const t = translations.en
const hindi = { name: 'Hindi', lang: 'hi-IN', localService: true, default: true }

let spoken
let listeners
let synth
let voices

const installSpeech = () => {
  spoken = []
  listeners = {}
  voices = []
  synth = {
    speak: vi.fn((u) => spoken.push(u)),
    cancel: vi.fn(),
    getVoices: () => voices,
    addEventListener: (name, fn) => (listeners[name] = fn),
    removeEventListener: (name) => delete listeners[name],
  }
  vi.stubGlobal('speechSynthesis', synth)
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(text) { this.text = text } })
}

describe('SpokenReply', () => {
  beforeEach(installSpeech)
  afterEach(() => vi.unstubAllGlobals())

  it('speaks the reply on its own when asked to, once, and shows how to stop', () => {
    const { rerender } = renderThemed(<SpokenReply text="Rest. Drink water." voice={hindi} autoPlay t={t} />)
    expect(spoken.length).toBeGreaterThan(0)
    expect(spoken[0].voice).toBe(hindi)
    expect(screen.getByRole('button', { name: t.speak_stop })).toHaveAttribute('aria-pressed', 'true')
    const count = spoken.length
    // Browsers hand out a new voice object whenever they reload their list: that must not start the reply again.
    rerender(<SpokenReply text="Rest. Drink water." voice={{ ...hindi }} autoPlay t={t} />)
    expect(spoken).toHaveLength(count)
  })

  it('waits for a tap when not asked to start on its own', () => {
    renderThemed(<SpokenReply text="Hello there." voice={hindi} t={t} />)
    expect(spoken).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: t.speak_listen }))
    expect(spoken).toHaveLength(1)
  })

  it('goes back to "listen" when the reply ends, and can be stopped part-way', () => {
    renderThemed(<SpokenReply text="Hello there." voice={hindi} autoPlay t={t} />)
    act(() => spoken.at(-1).onend())
    expect(screen.getByRole('button', { name: t.speak_listen })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', { name: t.speak_listen }))
    synth.cancel.mockClear()
    fireEvent.click(screen.getByRole('button', { name: t.speak_stop }))
    expect(synth.cancel).toHaveBeenCalled()
    expect(screen.getByRole('button', { name: t.speak_listen })).toBeInTheDocument()
  })

  it('says so when the device cannot speak it, and the text still stands', () => {
    renderThemed(<SpokenReply text="Hello there." voice={hindi} autoPlay t={t} />)
    act(() => spoken.at(-1).onerror({ error: 'synthesis-failed' }))
    expect(screen.getByRole('status')).toHaveTextContent(t.speak_failed)
    expect(screen.getByRole('button', { name: t.speak_listen })).toBeInTheDocument()
  })

  it('stops speaking when the result leaves the screen', () => {
    const { unmount } = renderThemed(<SpokenReply text="Hello there." voice={hindi} autoPlay t={t} />)
    synth.cancel.mockClear()
    unmount()
    expect(synth.cancel).toHaveBeenCalled()
  })
})

describe('useDeviceVoice', () => {
  beforeEach(installSpeech)
  afterEach(() => vi.unstubAllGlobals())

  it('finds the voice for the language, and the one that arrives later', () => {
    const { result } = renderHook(() => useDeviceVoice('hi'))
    expect(result.current).toBeNull() // browsers fill their list late
    voices = [hindi]
    act(() => listeners.voiceschanged())
    expect(result.current).toBe(hindi)
  })

  it('follows the language', () => {
    voices = [hindi]
    const { result, rerender } = renderHook(({ language }) => useDeviceVoice(language), { initialProps: { language: 'hi' } })
    expect(result.current).toBe(hindi)
    rerender({ language: 'en' })
    expect(result.current).toBeNull()
  })

  it('stops listening for new voices when the screen goes away', () => {
    const { unmount } = renderHook(() => useDeviceVoice('hi'))
    expect(listeners.voiceschanged).toBeTypeOf('function')
    unmount()
    expect(listeners.voiceschanged).toBeUndefined()
  })

  it('has no voice in a browser that cannot speak', () => {
    vi.unstubAllGlobals()
    const { result } = renderHook(() => useDeviceVoice('hi'))
    expect(result.current).toBeNull()
  })
})
