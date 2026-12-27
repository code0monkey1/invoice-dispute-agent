import { useState, useEffect, useRef } from 'react'
import { Check, Pause, Play, RotateCcw, FileText, Search, PenLine, Send, Inbox, AlertTriangle, BadgeCheck, Mail, Scale, FileUp } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'


// ─── Agent run script ────────────────────────────────────────────────────────

type Mood = 'happy' | 'focused' | 'distressed'


const FACES: Record<Mood, string> = {
  happy: '/presenter/woman-happy.jpg',
  focused: '/presenter/woman-focused.jpg',
  distressed: '/presenter/woman-distressed.jpg',
}


interface Draft {
  subject: string
  body: string[]
}


interface RunEvent {
  who: 'agent' | 'you'
  date: string
  icon: LucideIcon
  title: string
  detail?: string
  file?: string
  fields?: [string, string][]
  draft?: Draft
  mood: Mood
  thought: string
}


const FRIENDLY_DRAFT: Draft = {
  subject: 'A reminder about invoice INV-042',
  body: [
    'Hi Sam,',
    'Invoice INV-042 for $5,000 was due on 2 April. When can I expect payment?',
    'Thanks, Lena',
  ],
}


const FORMAL_DRAFT: Draft = {
  subject: 'Invoice INV-042: payment overdue',
  body: [
    'Hello Sam,',
    'Our 3 March contract covers this work, so the full $5,000 stands.',
    'Please pay the balance within 7 business days.',
  ],
}


const RUN: RunEvent[] = [
  {
    who: 'you', date: '16 Apr', icon: FileUp, title: 'Added the invoice PDF',
    file: 'INV-042_ClientCo.pdf',
    mood: 'happy', thought: 'I drop in the PDF. No retyping.',
  },
  {
    who: 'agent', date: '16 Apr', icon: FileText, title: 'Read the PDF',
    fields: [
      ['Invoice', 'INV-042'],
      ['Client', 'Client Co.'],
      ['Email', 'sam@clientco.com'],
      ['Amount', '$5,000.00'],
      ['Due', '2 April'],
      ['Jurisdiction', 'Oregon'],
    ],
    mood: 'happy', thought: 'Back to client work. The agent takes it from here.',
  },
  {
    who: 'agent', date: '16 Apr', icon: Search, title: 'Checked the invoice status',
    detail: 'Unpaid. 14 days overdue.',
    mood: 'happy', thought: 'Back to client work. The agent takes it from here.',
  },
  {
    who: 'agent', date: '16 Apr', icon: PenLine, title: 'Drafted a friendly reminder',
    mood: 'happy', thought: 'Back to client work. The agent takes it from here.',
  },
  {
    who: 'you', date: '16 Apr', icon: Mail, title: 'Approve the reminder',
    draft: FRIENDLY_DRAFT,
    mood: 'focused', thought: 'I read it, then approve it.',
  },
  {
    who: 'agent', date: '16 Apr', icon: Send, title: 'Sent from your Gmail',
    detail: 'Watching for a reply.',
    mood: 'happy', thought: 'Back to my own work.',
  },
  {
    who: 'agent', date: '18 Apr', icon: AlertTriangle, title: 'Client disputed the invoice',
    detail: '“We don\'t approve this invoice. Please clarify the scope and terms.”',
    mood: 'distressed', thought: "A dispute. The email I'd put off for a week.",
  },
  {
    who: 'agent', date: '18 Apr', icon: Inbox, title: 'Summarized the dispute',
    detail: 'Suggested a firmer, formal reply.',
    mood: 'distressed', thought: "A dispute. The email I'd put off for a week.",
  },
  {
    who: 'you', date: '18 Apr', icon: Scale, title: 'Moved it to Formal',
    detail: 'Escalating is always your call.',
    mood: 'focused', thought: 'Firmer it is. My call.',
  },
  {
    who: 'agent', date: '18 Apr', icon: FileText, title: 'Drafted a formal reply',
    detail: 'Cited the agreed contract and payment terms.',
    mood: 'focused', thought: 'Firmer it is. My call.',
  },
  {
    who: 'you', date: '18 Apr', icon: Mail, title: 'Approve the formal reply',
    draft: FORMAL_DRAFT,
    mood: 'focused', thought: 'Firm, polite, numbers right.',
  },
  {
    who: 'agent', date: '18 Apr', icon: Send, title: 'Sent from your Gmail',
    detail: 'Watching for a reply.',
    mood: 'focused', thought: 'Firm, polite, numbers right.',
  },
  {
    who: 'agent', date: '22 Apr', icon: BadgeCheck, title: 'Client promised payment',
    detail: '“Paying in full on Friday.” Saved on the invoice, with a suggestion to mark it pending.',
    mood: 'happy', thought: "A payment date, and I didn't write a single email.",
  },
]


// Derived from RUN so the copy never drifts from the demo.
const YOUR_STEPS = RUN.filter((e) => e.who === 'you').length


const STEP_MS = 1500

const CHECKPOINT_MS = 5000

const END_HOLD_MS = 5000


// ─── Agent run (the hero demo) ───────────────────────────────────────────────

function DraftCard({ draft, pending, onApprove }: { draft: Draft; pending: boolean; onApprove: () => void }) {
  return (
    <div className="mt-2">
      <p className="text-[14px] text-body">
        To sam@clientco.com
      </p>
      <p className="text-[16px] font-semibold">{draft.subject}</p>
      <div className="font-serif pt-2 pb-3 text-[16px] leading-[1.6] text-ink space-y-1.5">
        {draft.body.map((line) => <p key={line}>{line}</p>)}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {pending ? (
          <>
            <button
              onClick={onApprove}
              className="inline-flex items-center gap-2 btn-coral rounded-lg font-semibold text-[16px] px-4 min-h-11"
            >
              <Check className="w-4 h-4" strokeWidth={2.5} />
              Approve and send
            </button>
            <span className="text-[14px] text-body">You can also edit or reject it.</span>
          </>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-green">
            <Check className="w-4 h-4" strokeWidth={2.5} />
            Approved by you
          </span>
        )}
      </div>
    </div>
  )
}


function Freelancer({ mood, thought, live }: { mood: Mood; thought: string; live: boolean }) {
  return (
    <figure className="flex items-center gap-4">
      <div className="relative w-20 h-20 shrink-0 rounded-xl overflow-hidden bg-tint">
        {(Object.keys(FACES) as Mood[]).map((m) => (
          <img
            key={m}
            src={FACES[m]}
            alt=""
            width={148}
            height={148}
            className={`absolute inset-0 w-full h-full object-cover transition-opacity duration-500 motion-reduce:transition-none ${m === mood ? 'opacity-100' : 'opacity-0'}`}
          />
        ))}
      </div>
      <figcaption className="min-w-0">
        <p
          className="text-[16px] leading-[1.4] font-medium"
          aria-live={live ? 'polite' : 'off'}
        >
          “{thought}”
        </p>
        <p className="mt-1.5 text-[14px] text-muted">Lena, freelance illustrator</p>
      </figcaption>
    </figure>
  )
}


export function AgentRun() {
  const reducedMotion = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  // `shown` is how many events are on screen. A draft that is the last event
  // shown is a pending checkpoint; revealing the next event approves it.
  const [shown, setShown] = useState(reducedMotion ? RUN.length : 1)
  const [playing, setPlaying] = useState(!reducedMotion)
  // Reading a step holds the run still: the pointer over the log, or focus on Approve.
  const [held, setHeld] = useState(false)
  const logRef = useRef<HTMLOListElement>(null)
  // Announce steps only once the visitor takes control, so a screen reader
  // does not narrate the auto-playing demo from page load.
  const [interacted, setInteracted] = useState(false)

  const current = RUN[shown - 1]
  const pending = Boolean(current.draft)
  const finished = shown === RUN.length

  useEffect(() => {
    if (!playing || held) return
    const delay = finished ? END_HOLD_MS : pending ? CHECKPOINT_MS : STEP_MS
    const timer = setTimeout(() => setShown((n) => (n >= RUN.length ? 1 : n + 1)), delay)
    return () => clearTimeout(timer)
  }, [shown, playing, held, pending, finished])

  useEffect(() => {
    const log = logRef.current
    if (log) log.scrollTo({ top: log.scrollHeight, behavior: reducedMotion ? 'auto' : 'smooth' })
  }, [shown, reducedMotion])

  const approve = () => {
    setInteracted(true)
    setHeld(false)
    setShown((n) => n + 1)
    // The Approve button is about to go; keep keyboard users where they were.
    logRef.current?.focus({ preventScroll: true })
  }
  const togglePlaying = () => {
    setInteracted(true)
    setPlaying((p) => !p)
  }
  const replay = () => {
    setInteracted(true)
    setShown(1)
    setPlaying(true)
  }

  return (
    <div aria-labelledby="run-title" role="region" className="@container">
      <div className="rounded-xl bg-white border border-line shadow-card">
        {/* Tall enough for the longest thought, so the page never shifts as the run plays. */}
        <div className="px-5 py-3.5 min-h-[146px] lg:min-h-[108px] border-b border-line flex items-center">
          <Freelancer mood={current.mood} thought={current.thought} live={interacted} />
        </div>

        <div className="flex flex-col min-w-0">
          <div className="flex items-center justify-between gap-4 px-5 py-3.5 border-b border-line">
            <h2 id="run-title" className="text-[18px] font-semibold">
              Example run for <span className="whitespace-nowrap">INV-042</span>
            </h2>
            <div className="flex items-center gap-1">
              <button
                onClick={togglePlaying}
                aria-label={playing ? 'Pause the example' : 'Play the example'}
                className="w-11 h-11 rounded-lg flex items-center justify-center hover:bg-tint"
              >
                {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              </button>
              <button
                onClick={replay}
                aria-label="Replay the example from the start"
                className="w-11 h-11 rounded-lg flex items-center justify-center hover:bg-tint"
              >
                <RotateCcw className="w-4 h-4" />
              </button>
            </div>
          </div>

          <div className="px-5 py-3.5 border-b border-line">
            <div className="flex items-center justify-between gap-3 h-6 text-[14px]">
              <span className="text-body tabular-nums" aria-live={interacted ? 'polite' : 'off'}>
                Step {shown} of {RUN.length}
              </span>
              {finished ? (
                <span className="font-semibold text-green">Payment promised</span>
              ) : pending ? (
                <span className="rounded-md bg-coral text-ink font-semibold px-2.5 py-0.5">Your turn</span>
              ) : (
                <span className="font-semibold">{current.who === 'you' ? 'You' : 'Agent working'}</span>
              )}
            </div>
            <p className="sr-only">{`${YOUR_STEPS} of the ${RUN.length} steps are yours: adding the invoice, deciding to escalate, and approving each email.`}</p>
            <ol className="mt-2 flex gap-1" aria-hidden="true">
              {RUN.map((event, i) => {
                const done = i < shown
                const isYou = event.who === 'you'
                const color = isYou
                  ? done ? 'bg-coral' : 'bg-you-line'
                  : done ? 'bg-ink' : 'bg-line'
                return (
                  <li key={i} className={`h-1.5 flex-1 rounded-full ${color}`} />
                )
              })}
            </ol>
          </div>

          <ol
            ref={logRef}
            tabIndex={0}
            aria-label="Steps so far"
            onPointerEnter={(e) => { if (e.pointerType === 'mouse') setHeld(true) }}
            onPointerLeave={() => setHeld(false)}
            onFocus={(e) => { if (e.target !== e.currentTarget) setHeld(true) }}
            onBlur={() => setHeld(false)}
            className="h-[430px] @md:h-[clamp(300px,46vh,420px)] overflow-y-auto px-2 sm:px-3 py-3"
          >
            {RUN.slice(0, shown).map((event, i) => {
              const Icon = event.icon
              const isYou = event.who === 'you'
              const isPending = Boolean(event.draft) && i === shown - 1
              return (
                <li
                  key={i}
                  className={`grid grid-cols-[50px_24px_minmax(0,1fr)] gap-x-2.5 rounded-lg p-3 animate-[runIn_.35s_ease-out] motion-reduce:animate-none ${
                    isYou ? 'bg-you' : ''
                  }`}
                >
                  <span className="text-[14px] text-body tabular-nums pt-0.5">{event.date}</span>
                  <Icon className="w-[18px] h-[18px] mt-[3px]" />
                  <div className="min-w-0">
                    <p className="text-[16px] font-semibold leading-normal">
                      <span className="sr-only">{isYou ? 'You: ' : 'Agent: '}</span>
                      {event.title}
                    </p>
                    {event.detail && <p className="mt-0.5 text-[16px] leading-[1.5] text-body">{event.detail}</p>}
                  </div>
                  {/* Details use the full width on phones, and line up with the title above that. */}
                  <div className="min-w-0 col-span-full @md:col-span-1 @md:col-start-3">
                    {event.file && (
                      <p className="mt-2 text-[16px] font-medium">
                        {event.file}
                        <span className="block text-[14px] font-normal text-body">48 KB, uploaded</span>
                      </p>
                    )}
                    {event.fields && (
                      <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-[16px]">
                        {event.fields.map(([label, value]) => (
                          <div key={label} className="contents">
                            <dt className="text-muted">{label}</dt>
                            <dd className="font-semibold break-words">{value}</dd>
                          </div>
                        ))}
                      </dl>
                    )}
                    {event.draft && <DraftCard draft={event.draft} pending={isPending} onApprove={approve} />}
                  </div>
                </li>
              )
            })}
          </ol>
        </div>
      </div>
      <p className="mt-3 min-h-[42px] text-[14px] text-muted">
        {pending ? 'Your turn. Approve it, or the example continues in a few seconds.' : `You do ${YOUR_STEPS} of the ${RUN.length} steps. Nothing here is actually sent.`}
      </p>
    </div>
  )
}
