import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AudioPlayer } from '../../../src/features/assessment/AudioPlayer.jsx'
import { renderThemed, translations } from '../../render.jsx'

const t = translations.en

let play
let pause
let load

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(console, 'log').mockImplementation(() => {})
  vi.spyOn(console, 'error').mockImplementation(() => {})
  play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  pause = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  load = vi.spyOn(HTMLMediaElement.prototype, 'load').mockImplementation(() => {})
})
afterEach(() => vi.useRealTimers())

const audioElement = () => document.querySelector('audio')

// The player waits 1.5 s for the server, then loads; this plays the browser's side of a successful load.
const finishLoading = async (duration = 12) => {
  await act(() => vi.advanceTimersByTimeAsync(1500))
  const audio = audioElement()
  Object.defineProperty(audio, 'duration', { value: duration, configurable: true })
  await act(async () => {
    audio.dispatchEvent(new Event('loadedmetadata'))
    audio.dispatchEvent(new Event('canplaythrough'))
  })
  return audio
}

describe('AudioPlayer', () => {
  it('loads the reply with a fresh address and plays and pauses it', async () => {
    renderThemed(<AudioPlayer audioUrl="/api/v2/cases/x/assessments/y/speech" t={t} />)
    expect(screen.getByText(t.audio_loading)).toBeInTheDocument()
    const audio = await finishLoading()
    expect(audio.src).toMatch(/\/speech\?t=\d+$/)
    expect(load).toHaveBeenCalled()
    expect(screen.getByText('0:00 / 0:12')).toBeInTheDocument()

    const button = screen.getByTitle(t.audio_play)
    await act(async () => fireEvent.click(button))
    expect(play).toHaveBeenCalledTimes(1)
    await act(async () => fireEvent.click(screen.getByTitle(t.audio_pause)))
    expect(pause).toHaveBeenCalledTimes(1)
  })

  it('starts by itself when asked', async () => {
    renderThemed(<AudioPlayer audioUrl="/a.wav?x=1" autoPlay t={t} />)
    const audio = await finishLoading()
    expect(audio.src).toContain('/a.wav?x=1&t=')
    expect(play).toHaveBeenCalledTimes(1)
    expect(screen.getByTitle(t.audio_pause)).toBeInTheDocument()
  })

  it('carries on when the browser will not start sound by itself', async () => {
    play.mockRejectedValue(new Error('NotAllowed'))
    renderThemed(<AudioPlayer audioUrl="/a.wav" autoPlay t={t} />)
    await finishLoading()
    expect(screen.getByTitle(t.audio_play)).toBeInTheDocument()
    expect(screen.queryByText(t.audio_error, { exact: false })).not.toBeInTheDocument()
  })

  it('tells the worker, in their language, when play is refused after a tap', async () => {
    renderThemed(<AudioPlayer audioUrl="/a.wav" t={t} />)
    await finishLoading()
    play.mockRejectedValue(Object.assign(new Error('blocked'), { name: 'NotAllowedError' }))
    await act(async () => fireEvent.click(screen.getByTitle(t.audio_play)))
    expect(screen.getByText(t.audio_error, { exact: false })).toBeInTheDocument()
  })

  it('changes speed and seeks along the bar', async () => {
    renderThemed(<AudioPlayer audioUrl="/a.wav" t={t} />)
    const audio = await finishLoading(10)
    fireEvent.click(screen.getByText('1x'))
    fireEvent.click(screen.getByText('1.5x'))
    expect(audio.playbackRate).toBe(1.5)
    expect(screen.getByText('1.5x')).toBeInTheDocument()

    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({ left: 0, width: 200 })
    const progress = document.querySelector('div > div[style*="width"]')?.parentElement // the bar that seeks
    expect(progress).toBeTruthy()
    fireEvent.click(progress, { clientX: 100 })
    expect(audio.currentTime).toBe(5)
  })

  it('closes the speed menu when the person taps elsewhere', async () => {
    renderThemed(<AudioPlayer audioUrl="/a.wav" t={t} />)
    await finishLoading()
    fireEvent.click(screen.getByText('1x'))
    expect(screen.getByText('2x')).toBeInTheDocument()
    fireEvent.mouseDown(document.body)
    expect(screen.queryByText('2x')).not.toBeInTheDocument()
  })

  it('shows progress while playing and goes back to the start at the end', async () => {
    renderThemed(<AudioPlayer audioUrl="/a.wav" autoPlay t={t} />)
    const audio = await finishLoading(60)
    Object.defineProperty(audio, 'currentTime', { value: 65, configurable: true, writable: true })
    await act(async () => audio.dispatchEvent(new Event('timeupdate')))
    expect(screen.getByText('1:05 / 1:00')).toBeInTheDocument()
    await act(async () => audio.dispatchEvent(new Event('ended')))
    expect(screen.getByText('0:00 / 1:00')).toBeInTheDocument()
  })

  it('shows an error after three failed loads, and can try again or open the file', async () => {
    const open = vi.spyOn(window, 'open').mockImplementation(() => null)
    renderThemed(<AudioPlayer audioUrl="/a.wav" t={t} />)
    for (let attempt = 0; attempt < 3; attempt += 1) {
      await act(() => vi.advanceTimersByTimeAsync(attempt === 0 ? 1500 : 2000))
      await act(async () => audioElement().dispatchEvent(new Event('error')))
    }
    expect(screen.getByText(t.audio_error, { exact: false })).toBeInTheDocument()

    fireEvent.click(screen.getByText(t.audio_open))
    expect(open).toHaveBeenCalledWith('/a.wav', '_blank', 'noopener,noreferrer')
    fireEvent.click(screen.getByText(t.audio_retry))
    expect(audioElement().src).toMatch(/\?retry=\d+$/)
    expect(screen.queryByText(t.audio_error, { exact: false })).not.toBeInTheDocument()
  })
})
