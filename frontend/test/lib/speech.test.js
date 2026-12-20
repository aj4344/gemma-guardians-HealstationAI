import { afterEach, describe, expect, it, vi } from 'vitest'
import { canSpeak, pickVoice, primaryLanguage, speakText, splitForSpeech } from '../../src/lib/speech.js'

const voice = (name, lang, localService = true, isDefault = false) => ({ name, lang, localService, default: isDefault })

describe('pickVoice', () => {
  it('uses a voice that runs on the device', () => {
    expect(pickVoice([voice('Hindi', 'hi-IN')], 'hi').name).toBe('Hindi')
  })

  it('never uses a network voice: it would send the reply to a remote service', () => {
    expect(pickVoice([voice('Cloud Hindi', 'hi-IN', false)], 'hi')).toBeNull()
    expect(pickVoice([voice('Cloud', 'en-IN', false), voice('Local', 'en-US', true)], 'en').name).toBe('Local')
  })

  it('needs a voice for the language itself', () => {
    expect(pickVoice([voice('English', 'en-US')], 'hi')).toBeNull()
    expect(pickVoice([voice('Hindi', 'hi-IN')], 'mr')).toBeNull()
    expect(pickVoice([], 'en')).toBeNull()
    expect(pickVoice(undefined, 'en')).toBeNull()
  })

  it('prefers the Indian voice, then the default voice', () => {
    const voices = [voice('US', 'en-US', true, true), voice('India', 'en-IN'), voice('UK', 'en-GB')]
    expect(pickVoice(voices, 'en').name).toBe('India')
    expect(pickVoice([voice('US', 'en-US'), voice('US default', 'en-US', true, true)], 'en').name).toBe('US default')
  })

  it('reads the language tag however the platform writes it', () => {
    expect(pickVoice([voice('Hindi', 'hi_IN')], 'hi').name).toBe('Hindi')
    expect(pickVoice([voice('Marathi', 'mar-IND')], 'mr').name).toBe('Marathi')
    expect(pickVoice([voice('Hindi', 'HI-in')], 'hi').name).toBe('Hindi')
    expect(primaryLanguage('eng-IND')).toBe('en')
    expect(primaryLanguage(undefined)).toBe('')
  })
})

describe('splitForSpeech', () => {
  it('keeps short text in one piece', () => {
    expect(splitForSpeech('Rest and drink water.')).toEqual(['Rest and drink water.'])
  })

  it('splits at sentence ends, including the Devanagari danda', () => {
    const text = `${'a'.repeat(100)}. ${'b'.repeat(100)}। ${'c'.repeat(100)}!`
    const chunks = splitForSpeech(text, 150)
    expect(chunks).toHaveLength(3)
    expect(chunks.every((chunk) => chunk.length <= 150)).toBe(true)
  })

  it('cuts a sentence that is too long at a space', () => {
    const chunks = splitForSpeech(Array.from({ length: 80 }, () => 'word').join(' '), 100)
    expect(chunks.length).toBeGreaterThan(2)
    expect(chunks.every((chunk) => chunk.length <= 100)).toBe(true)
    expect(chunks.join(' ')).toBe(Array.from({ length: 80 }, () => 'word').join(' '))
  })

  it('cuts at the limit when there is no space to cut at', () => {
    const chunks = splitForSpeech('x'.repeat(250), 100)
    expect(chunks.map((chunk) => chunk.length)).toEqual([100, 100, 50])
  })

  it('has nothing to say for nothing', () => {
    expect(splitForSpeech('')).toEqual([])
    expect(splitForSpeech(null)).toEqual([])
    expect(splitForSpeech('  \n ')).toEqual([])
  })
})

describe('speaking', () => {
  const install = () => {
    const spoken = []
    const synth = { speak: vi.fn((u) => spoken.push(u)), cancel: vi.fn() }
    class Utterance {
      constructor(text) {
        this.text = text
      }
    }
    vi.stubGlobal('speechSynthesis', synth)
    vi.stubGlobal('SpeechSynthesisUtterance', Utterance)
    return { synth, spoken }
  }
  afterEach(() => vi.unstubAllGlobals())

  it('knows whether the browser can speak at all', () => {
    expect(canSpeak()).toBe(false)
    install()
    expect(canSpeak()).toBe(true)
  })

  it('speaks each piece with the chosen voice and reports the end', () => {
    const { spoken, synth } = install()
    const onEnd = vi.fn()
    const hindi = voice('Hindi', 'hi-IN')
    speakText(`${'a'.repeat(120)}. ${'b'.repeat(120)}.`, hindi, { onEnd })
    expect(synth.cancel).toHaveBeenCalled() // anything said before is cut off first
    expect(spoken).toHaveLength(2)
    expect(spoken.every((u) => u.voice === hindi && u.lang === 'hi-IN')).toBe(true)
    spoken[0].onend?.()
    expect(onEnd).not.toHaveBeenCalled()
    spoken[1].onend()
    expect(onEnd).toHaveBeenCalledTimes(1)
  })

  it('stops when asked, and then says nothing more', () => {
    const { spoken, synth } = install()
    const onEnd = vi.fn()
    const stop = speakText('Hello there.', voice('English', 'en-IN'), { onEnd })
    synth.cancel.mockClear()
    stop()
    expect(synth.cancel).toHaveBeenCalled()
    spoken[0].onend()
    expect(onEnd).not.toHaveBeenCalled()
  })

  it('reports an engine failure once, and ignores the interruption it causes itself', () => {
    const { spoken } = install()
    const onError = vi.fn()
    speakText('One. Two.', voice('English', 'en-IN'), { onError })
    spoken[0].onerror({ error: 'interrupted' })
    spoken[0].onerror({ error: 'canceled' })
    expect(onError).not.toHaveBeenCalled()
    spoken[0].onerror({ error: 'synthesis-failed' })
    spoken[0].onerror({ error: 'synthesis-failed' })
    expect(onError).toHaveBeenCalledTimes(1)
    expect(onError).toHaveBeenCalledWith('synthesis-failed')
  })

  it('ends at once when there is nothing to say', () => {
    install()
    const onEnd = vi.fn()
    speakText('   ', voice('English', 'en-IN'), { onEnd })
    expect(onEnd).toHaveBeenCalledTimes(1)
  })
})
