import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { useDialog } from '../../src/lib/dialog.js'

function Harness({ onClose, active = true }) {
  const ref = useDialog(onClose, active)
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Test dialog" tabIndex={-1}>
      <button>Inside</button>
    </div>
  )
}

function Opener({ onClose = () => {} }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button onClick={() => setOpen(true)}>Open</button>
      {open && <Harness onClose={() => { onClose(); setOpen(false) }} />}
    </>
  )
}

describe('useDialog', () => {
  it('moves the focus into the dialog when it opens', () => {
    render(<Harness onClose={() => {}} />)
    expect(screen.getByRole('dialog')).toHaveFocus()
  })

  it('closes on Escape, and on nothing else', async () => {
    const onClose = vi.fn()
    render(<Harness onClose={onClose} />)
    await userEvent.keyboard('a{Enter}{Tab}')
    expect(onClose).not.toHaveBeenCalled()
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('gives the focus back to what opened it', async () => {
    render(<Opener />)
    const opener = screen.getByRole('button', { name: 'Open' })
    await userEvent.click(opener)
    expect(screen.getByRole('dialog')).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(opener).toHaveFocus()
  })

  it('does not take the focus again when the page around it re-renders', async () => {
    const { rerender } = render(<Harness onClose={() => {}} />)
    screen.getByRole('button', { name: 'Inside' }).focus()
    rerender(<Harness onClose={() => {}} />) // a new onClose each render, as an inline arrow makes
    expect(screen.getByRole('button', { name: 'Inside' })).toHaveFocus()
  })

  it('calls the latest onClose, not the one it was opened with', async () => {
    const first = vi.fn()
    const second = vi.fn()
    const { rerender } = render(<Harness onClose={first} />)
    rerender(<Harness onClose={second} />)
    await userEvent.keyboard('{Escape}')
    expect(first).not.toHaveBeenCalled()
    expect(second).toHaveBeenCalledTimes(1)
  })

  it('listens only while it is active', async () => {
    const onClose = vi.fn()
    const { rerender } = render(<Harness onClose={onClose} active={false} />)
    await userEvent.keyboard('{Escape}')
    expect(onClose).not.toHaveBeenCalled()
    rerender(<Harness onClose={onClose} active />)
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
    rerender(<Harness onClose={onClose} active={false} />)
    await userEvent.keyboard('{Escape}')
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('stops listening when the dialog goes away', async () => {
    const onClose = vi.fn()
    const { unmount } = render(<Harness onClose={onClose} />)
    unmount()
    await userEvent.keyboard('{Escape}')
    expect(onClose).not.toHaveBeenCalled()
  })
})
