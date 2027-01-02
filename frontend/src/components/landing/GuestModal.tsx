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
    <div className="fixed inset-0 bg-gray-900/40 backdrop-blur-sm z-[100] flex items-center justify-center p-4" onClick={onClose}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="guest-title"
        className="bg-white rounded-3xl w-full max-w-sm border border-orange-100/80 shadow-2xl shadow-orange-200/30 overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="bg-gradient-to-r from-[#FF6B35] to-[#FF8F65] px-6 py-5 flex items-start justify-between gap-4 text-white">
          <div>
            <h2 id="guest-title" className="text-xl font-bold font-[family-name:var(--font-heading)]">Try the demo</h2>
            <p className="text-white/85 text-sm mt-1">No sign-up. Guest sessions are temporary.</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="p-2.5 -m-2.5 text-white/80 hover:text-white">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6">
          <label className="block">
            <span className="block text-sm font-bold text-gray-700 mb-1.5">Your name</span>
            <input
              ref={inputRef}
              type="text"
              value={name}
              onChange={(e) => onNameChange(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && onEnter()}
              placeholder="e.g. Sam"
              className="w-full rounded-xl border border-gray-200 bg-gray-50 px-3.5 py-2.5 text-[16px] text-gray-900 focus:outline-none focus:ring-2 focus:ring-[#FF6B35]/35 focus:border-[#FF6B35]/60"
            />
          </label>

          <button
            onClick={onEnter}
            disabled={!name.trim()}
            className="mt-4 w-full rounded-xl bg-gradient-to-r from-[#FF6B35] to-[#FF8F65] hover:from-[#F2551C] hover:to-[#FF6B35] text-white font-bold text-sm py-3.5 shadow-lg shadow-orange-300/35 disabled:opacity-50 transition-all font-[family-name:var(--font-heading)]"
          >
            Start the demo
          </button>

          <div className="flex items-center gap-3 my-4 text-xs text-gray-400">
            <span className="h-px flex-1 bg-gray-100" />or<span className="h-px flex-1 bg-gray-100" />
          </div>

          <button
            onClick={onGoogle}
            className="w-full inline-flex items-center justify-center gap-2.5 rounded-xl border border-gray-200 bg-white hover:bg-gray-50 text-gray-700 font-bold text-sm py-3 shadow-sm transition-all font-[family-name:var(--font-heading)]"
          >
            <GoogleIcon />
            Sign in with Google to save your data
          </button>
        </div>
      </div>
    </div>
  )
}
