import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { GoogleIcon } from './GoogleIcon'


// ─── Guest modal ─────────────────────────────────────────────────────────────

interface GuestModalProps {
  name: string
  onNameChange: (name: string) => void
  onEnter: () => void
  onGoogle: () => void
  onClose: () => void
}


export function GuestModal({ name, onNameChange, onEnter, onGoogle, onClose }: GuestModalProps) {
  // Keep the latest onClose in a ref so the key listener is added once, not on every parent render.
  const onCloseRef = useRef(onClose)
  useEffect(() => { onCloseRef.current = onClose }, [onClose])
  const dialogRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  // Read while rendering: by the time an effect runs, the name field has focus.
  const [opener] = useState(() => document.activeElement)
  useEffect(() => {
    inputRef.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCloseRef.current()
      if (e.key !== 'Tab' || !dialogRef.current) return
      // Keep Tab inside the pop-up: wrap at both ends, and pull stray focus back in.
      const stops = dialogRef.current.querySelectorAll<HTMLElement>('button:not(:disabled), input')
      const first = stops[0]
      const last = stops[stops.length - 1]
      const active = document.activeElement
      const outside = !dialogRef.current.contains(active)
      if (e.shiftKey ? active === first || outside : active === last || outside) {
        e.preventDefault()
        ;(e.shiftKey ? last : first).focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      if (opener instanceof HTMLElement) opener.focus()
    }
  }, [opener])
  return (
    <div className="fixed inset-0 bg-ink/50 z-[100] flex items-center justify-center p-4" onClick={onClose}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="guest-title"
        className="bg-white rounded-xl w-full max-w-sm border border-line shadow-pop p-6 sm:p-7"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="guest-title" className="text-[22px] font-bold">Try the demo</h2>
            <p className="text-[16px] text-muted mt-1">No sign-up. Guest sessions are temporary.</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="p-2.5 -m-2.5 text-muted hover:text-ink">
            <X className="w-5 h-5" />
          </button>
        </div>

        <label className="block mt-6">
          <span className="block text-[16px] font-semibold mb-1.5">Your name</span>
          <input
            ref={inputRef}
            type="text"
            value={name}
            onChange={(e) => onNameChange(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onEnter()}
            placeholder="e.g. Sam"
            className="w-full rounded-lg border border-muted bg-card px-3.5 py-2.5 text-[16px] focus:outline-2 focus:outline-ink"
          />
        </label>

        <button
          onClick={onEnter}
          disabled={!name.trim()}
          className="mt-4 w-full rounded-lg btn-coral font-semibold text-[16px] py-3"
        >
          Start the demo
        </button>

        <div className="flex items-center gap-3 my-4 text-[14px] text-muted">
          <span className="h-px flex-1 bg-line" />or<span className="h-px flex-1 bg-line" />
        </div>

        <button
          onClick={onGoogle}
          className="w-full inline-flex items-center justify-center gap-2.5 rounded-lg border border-line font-semibold text-[16px] py-3 hover:border-ink"
        >
          <GoogleIcon />
          Sign in with Google to save your data
        </button>
      </div>
    </div>
  )
}
