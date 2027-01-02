import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'
import EscalationBadge from './EscalationBadge'
import { invoiceStatus } from './invoiceStatus'
import type { InvoiceStatusKind } from './invoiceStatus'
import { formatMoney, formatOverdue, shownAmounts } from './format'
import type { Invoice } from '../types'
import { usePrefetchConversation } from '../hooks/usePrefetchConversation'

type Filter = 'all' | 'you' | 'active' | 'promised' | 'paid'

const FILTERS: { id: Filter; label: string; match: (kind: InvoiceStatusKind) => boolean }[] = [
  { id: 'all', label: 'All', match: () => true },
  { id: 'you', label: 'Waiting for you', match: (k) => k === 'you' },
  // A promised invoice is still being chased (there's a follow-up date); Promised narrows to just those.
  { id: 'active', label: 'Being chased', match: (k) => k === 'agent' || k === 'client' || k === 'promised' || k === 'missed' },
  { id: 'promised', label: 'Promised', match: (k) => k === 'promised' || k === 'missed' },
  { id: 'paid', label: 'Settled', match: (k) => k === 'paid' },
]

const STATUS_STYLE: Record<InvoiceStatusKind, { dot: string; text: string }> = {
  you: { dot: 'bg-coral', text: 'text-[#B4410E] font-semibold' },
  client: { dot: 'bg-ink', text: 'text-ink font-semibold' },
  agent: { dot: 'bg-[#C9B8A6]', text: 'text-muted' },
  promised: { dot: 'bg-ink', text: 'text-ink font-semibold' },
  missed: { dot: 'bg-red', text: 'text-red font-semibold' },
  paid: { dot: 'bg-green', text: 'text-green font-semibold' },
}

interface InvoiceTableProps {
  invoices: Invoice[]
  onSettle?: (id: string) => Promise<void>
}

export default function InvoiceTable({ invoices, onSettle }: InvoiceTableProps) {
  const navigate = useNavigate()
  const prefetch = usePrefetchConversation()
  const [filter, setFilter] = useState<Filter>('all')
  const [confirmingId, setConfirmingId] = useState<string | null>(null)
  const [settlingId, setSettlingId] = useState<string | null>(null)
  const [settleError, setSettleError] = useState<string | null>(null)

  const settle = async (id: string) => {
    if (!onSettle) return
    setSettlingId(id)
    setSettleError(null)
    try {
      await onSettle(id)
      setConfirmingId(null)
    } catch (err) {
      setSettleError(err instanceof Error ? err.message : 'Could not mark this invoice as settled.')
    } finally {
      setSettlingId(null)
    }
  }

  const rows = invoices.map((inv) => ({ inv, status: invoiceStatus(inv) }))
  const active = FILTERS.find((f) => f.id === filter) ?? FILTERS[0]
  const visible = rows.filter((r) => active.match(r.status.kind))

  return (
    <section aria-labelledby="invoices-title">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <h2 id="invoices-title" className="text-[20px] font-bold text-gray-900 font-[family-name:var(--font-heading)]">Invoices</h2>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter invoices">
          {FILTERS.map((f) => {
            const count = rows.filter((r) => f.match(r.status.kind)).length
            const selected = f.id === filter
            return (
              <button
                key={f.id}
                onClick={() => setFilter(f.id)}
                aria-pressed={selected}
                className={`rounded-full px-3.5 py-1.5 text-[14px] font-semibold border transition-colors ${
                  selected ? 'bg-gray-900 text-white border-gray-900 shadow-sm' : 'bg-white border-orange-100 text-gray-700 hover:border-[#FF6B35]/60'
                }`}
              >
                {f.label} <span className={`tabular-nums ${selected ? 'text-white/70' : 'text-gray-400'}`}>{count}</span>
              </button>
            )
          })}
        </div>
      </div>

      <div className="mt-4 rounded-2xl bg-white border border-orange-100/80 shadow-sm overflow-hidden">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-orange-100/70 bg-orange-50/40 text-[13px] text-gray-500">
              <th className="font-medium px-5 py-3">Client</th>
              <th className="font-medium px-5 py-3 hidden md:table-cell">Invoice</th>
              <th className="font-medium px-5 py-3 text-right">Balance</th>
              <th className="font-medium px-5 py-3 text-right hidden md:table-cell">Overdue</th>
              <th className="font-medium px-5 py-3 hidden lg:table-cell">Tone</th>
              <th className="font-medium px-5 py-3 hidden sm:table-cell">Status</th>
              {onSettle && <th className="px-3 py-3"><span className="sr-only">Settle</span></th>}
              <th className="px-3 py-3 w-8"><span className="sr-only">Open</span></th>
            </tr>
          </thead>
          <tbody>
            {visible.map(({ inv, status }) => {
              const style = STATUS_STYLE[status.kind]
              const amounts = shownAmounts(inv)
              return (
                <tr
                  key={inv.id}
                  onClick={() => navigate(`/invoice/${inv.id}`)}
                  onMouseEnter={() => prefetch(inv.id)}
                  onFocus={() => prefetch(inv.id)}
                  className="border-b last:border-b-0 border-orange-100/50 hover:bg-orange-50/40 cursor-pointer group transition-colors"
                >
                  <td className="px-5 py-4">
                    <Link
                      to={`/invoice/${inv.id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="text-[16px] font-semibold hover:underline underline-offset-4"
                    >
                      {inv.client_name}
                    </Link>
                    <p className="text-[14px] text-muted truncate max-w-[26ch]">{inv.client_email}</p>
                    <p className={`sm:hidden mt-1 text-[14px] flex items-center gap-1.5 ${style.text}`}>
                      <span className={`w-2 h-2 rounded-full ${style.dot}`} />
                      {status.label}
                    </p>
                    {status.missed && <p className="sm:hidden mt-0.5 text-[14px] font-semibold text-red">{status.missed}</p>}
                  </td>
                  <td className="px-5 py-4 hidden md:table-cell text-[16px] text-body tabular-nums">{inv.invoice_id || inv.id}</td>
                  <td className="px-5 py-4 text-right">
                    <span className="text-[16px] font-semibold tabular-nums">{formatMoney(amounts.balance)}</span>
                    {amounts.paid > 0 && (
                      <p className="text-[14px] text-muted tabular-nums">{formatMoney(amounts.paid)} paid</p>
                    )}
                  </td>
                  <td className="px-5 py-4 text-right hidden md:table-cell text-[16px] text-body tabular-nums">
                    {formatOverdue(inv.days_overdue)}
                  </td>
                  <td className="px-5 py-4 hidden lg:table-cell">
                    <EscalationBadge level={inv.escalation_level} />
                  </td>
                  <td className="px-5 py-4 hidden sm:table-cell">
                    <span className={`inline-flex items-center gap-2 text-[16px] ${style.text}`}>
                      <span className={`w-2 h-2 rounded-full shrink-0 ${style.dot}`} />
                      {status.label}
                    </span>
                    {status.missed && <p className="mt-0.5 pl-4 text-[14px] font-semibold text-red">{status.missed}</p>}
                  </td>
                  {onSettle && (
                    <td className="px-3 py-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      {status.kind === 'paid' ? null : confirmingId === inv.id ? (
                        <span className="inline-flex items-center gap-1.5">
                          <button
                            onClick={() => settle(inv.id)}
                            disabled={settlingId === inv.id}
                            className="rounded-full px-3 py-1.5 text-[14px] font-semibold bg-green text-white hover:bg-[#17603F] disabled:opacity-60"
                          >
                            {settlingId === inv.id ? 'Settling…' : 'Yes, settled'}
                          </button>
                          <button
                            onClick={() => setConfirmingId(null)}
                            className="rounded-full px-3 py-1.5 text-[14px] font-semibold text-body hover:bg-[#F6EDE3]"
                          >
                            Cancel
                          </button>
                        </span>
                      ) : (
                        <button
                          onClick={() => { setSettleError(null); setConfirmingId(inv.id) }}
                          title="The agent stops all work on this invoice"
                          className="rounded-full px-3 py-1.5 text-[14px] font-semibold border border-line text-body hover:border-green hover:text-green"
                        >
                          Mark settled
                        </button>
                      )}
                    </td>
                  )}
                  <td className="px-3 py-4 text-[#C9B8A6] group-hover:text-ink">
                    <ChevronRight className="w-5 h-5" />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {settleError && (
          <p role="alert" className="px-5 py-3 text-[14px] text-[#B42318] border-t border-line">{settleError}</p>
        )}
        {visible.length === 0 && (
          <p className="px-5 py-8 text-center text-[16px] text-muted">No invoices here.</p>
        )}
      </div>
    </section>
  )
}
