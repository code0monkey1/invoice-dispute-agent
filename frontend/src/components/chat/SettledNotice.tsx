import { Check, Undo2 } from 'lucide-react'
import { useReopenInvoice } from '../../hooks/usePaymentProofs'

/** Settled, with a way back for a wrong tap or a payment that never arrived. */
export function SettledNotice({ invoiceId, canUndo }: { invoiceId?: string; canUndo: boolean }) {
  const reopen = useReopenInvoice(invoiceId ?? '')
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 rounded-xl bg-green-bg px-3 py-2.5 text-xs font-semibold text-green">
        <Check className="w-3.5 h-3.5 shrink-0" />
        Settled. The agent has stopped work on this invoice.
      </p>
      {canUndo && invoiceId && (
        <button type="button" onClick={() => reopen.mutate()} disabled={reopen.isPending}
          className="w-full inline-flex items-center justify-center gap-2 border border-line-2 bg-white hover:border-ink disabled:opacity-50 text-body text-xs font-bold rounded-xl py-2.5 transition-colors">
          <Undo2 className="w-3.5 h-3.5" aria-hidden />
          {reopen.isPending ? 'Undoing…' : 'Undo, not settled'}
        </button>
      )}
      {reopen.error && <p role="alert" className="text-xs font-semibold text-red">{reopen.error.message}</p>}
    </div>
  )
}
