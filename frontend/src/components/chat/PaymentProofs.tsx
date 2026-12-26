import { Check, CircleAlert, FileText, Minus, Receipt, X } from 'lucide-react'
import { usePaymentProofs } from '../../hooks/usePaymentProofs'
import type { PaymentProof } from '../../types'
import { formatMoney } from '../format'

// What the client's details show. Never "paid": only the owner can see their bank account.
function heading(proof: PaymentProof): string {
  switch (proof.verdict) {
    case 'matches': return "The client's payment details match this invoice"
    case 'partial': return `The client's details show a part payment of ${formatMoney(proof.amount ?? 0)}`
    case 'unclear': return 'The client says they paid, but some details are missing'
    case 'mismatch': return "The client's payment details don't match this invoice"
    case 'unreadable': return "The client sent a PDF that couldn't be checked"
  }
}

const HEADER_STYLE: Record<PaymentProof['verdict'], string> = {
  matches: 'bg-green-bg text-green',
  partial: 'bg-tint text-ink',
  unclear: 'bg-amber-bg text-amber',
  mismatch: 'bg-red-bg text-red',
  unreadable: 'bg-amber-bg text-amber',
}

const CHECK_ICON = {
  ok: <Check className="w-4 h-4 text-green" aria-label="OK" />,
  missing: <Minus className="w-4 h-4 text-amber" aria-label="Check this" />,
  problem: <CircleAlert className="w-4 h-4 text-red" aria-label="Problem" />,
}

const DECIDED: Record<string, string> = {
  accepted: 'You settled the invoice on this',
  recorded: 'You recorded this part payment',
  dismissed: 'You marked this as not received',
  undone: 'You settled on this, then undid it',
}

function Files({ proof, onOpen }: { proof: PaymentProof; onOpen: (index: number) => void }) {
  return proof.files.map((file, index) => file.available ? (
    <button key={index} type="button" onClick={() => onOpen(index)}
      className="inline-flex max-w-full items-center gap-2 rounded-lg border border-line-2 bg-white px-3 py-2 text-sm font-semibold text-ink hover:border-ink">
      <FileText className="w-4 h-4 shrink-0" aria-hidden />
      <span className="truncate">Open {file.name}</span>
    </button>
  ) : (
    <p key={index} className="text-sm text-muted break-words">{file.name} couldn't be saved. Ask the client to send it again as a PDF under 10 MB.</p>
  ))
}

/** Payment details waiting for the owner's decision. */
export function PaymentProofs({ invoiceId }: { invoiceId: string }) {
  const { proofs, decide, openFile } = usePaymentProofs(invoiceId)
  const waiting = proofs.filter(p => p.status === 'waiting')
  const error = decide.error ?? openFile.error

  return waiting.map(proof => {
    const partial = proof.verdict === 'partial'
    return (
      <section key={proof.id} aria-labelledby={`proof-${proof.id}`}
        className="mx-5 my-4 bg-white rounded-xl overflow-hidden border-2 border-line-2 shadow-card animate-fade-up">
        <div className={`${HEADER_STYLE[proof.verdict]} px-5 py-3.5 flex items-center gap-2.5`}>
          <Receipt className="w-5 h-5 shrink-0" aria-hidden />
          <h3 id={`proof-${proof.id}`} className="text-sm font-bold">{heading(proof)}</h3>
        </div>
        <div className="px-5 py-4 space-y-4">
          <ul className="space-y-2">
            {proof.checks.map(check => (
              <li key={check.id} className="flex gap-2.5 text-sm text-body leading-relaxed">
                <span className="mt-0.5 shrink-0">{CHECK_ICON[check.result]}</span>
                <span className="min-w-0 break-words">{check.text}</span>
              </li>
            ))}
          </ul>
          {proof.files.length > 0 && (
            <div className="flex flex-wrap gap-2"><Files proof={proof} onOpen={index => openFile.mutate({ proofId: proof.id, index })} /></div>
          )}
          {proof.email_text && (
            <details className="text-sm">
              <summary className="cursor-pointer font-semibold text-coral-text">Read the client's email</summary>
              <p className="mt-2 whitespace-pre-wrap break-words text-body border-l-2 border-line-2 pl-3">{proof.email_text}</p>
            </details>
          )}
        </div>
        <div className="px-5 py-4 border-t border-line bg-tint space-y-3">
          <p className="text-sm text-body">
            Check that the money is in your account first. This only shows what the client sent, and the app can't see your bank.
          </p>
          {error && <p role="alert" className="text-sm font-semibold text-red">{error.message}</p>}
          <div className="flex flex-col sm:flex-row gap-2">
            <button type="button" disabled={decide.isPending}
              onClick={() => decide.mutate({ proofId: proof.id, decision: partial ? 'record-payment' : 'settle' })}
              className="btn-coral flex-1 inline-flex items-center justify-center gap-2 text-sm font-bold rounded-xl px-4 py-3 shadow-card disabled:opacity-50">
              <Check className="w-4 h-4" aria-hidden />
              {partial ? `I received it, record ${formatMoney(proof.amount ?? 0)}` : 'I received it, mark as settled'}
            </button>
            <button type="button" disabled={decide.isPending}
              onClick={() => decide.mutate({ proofId: proof.id, decision: 'dismiss' })}
              className="flex-1 inline-flex items-center justify-center gap-2 bg-white text-body hover:border-ink text-sm font-bold rounded-xl px-4 py-3 border border-line-2 disabled:opacity-50">
              <X className="w-4 h-4" aria-hidden />
              Not received
            </button>
          </div>
        </div>
      </section>
    )
  })
}

/** Evidence the owner already decided on, kept with the invoice. */
export function DecidedPaymentProofs({ invoiceId }: { invoiceId: string }) {
  const { proofs, openFile } = usePaymentProofs(invoiceId)
  const decided = proofs.filter(p => p.status !== 'waiting')
  if (!decided.length) return null

  return (
    <section aria-labelledby="payment-evidence" className="bg-white border border-gray-200/80 rounded-xl overflow-hidden shadow-card">
      <div className="bg-tint px-5 py-3 border-b border-line flex items-center gap-2">
        <div className="w-6 h-6 rounded-lg bg-ink flex items-center justify-center"><Receipt className="w-3 h-3 text-white" aria-hidden /></div>
        <h3 id="payment-evidence" className="text-xs font-bold text-body uppercase tracking-widest">Payment evidence</h3>
      </div>
      <ul className="p-5 space-y-4">
        {decided.map(proof => (
          <li key={proof.id} className="space-y-2">
            <p className="text-sm font-semibold text-ink">{DECIDED[proof.status]}</p>
            {(proof.amount != null || proof.reference) && (
              <p className="text-sm text-body break-words">
                {[proof.amount != null && `${proof.amount.toLocaleString('en-US', { minimumFractionDigits: 2 })} ${proof.currency || 'USD'}`,
                  proof.paid_on && `paid on ${proof.paid_on}`,
                  proof.reference && `reference ${proof.reference}`].filter(Boolean).join(', ')}
              </p>
            )}
            <Files proof={proof} onOpen={index => openFile.mutate({ proofId: proof.id, index })} />
          </li>
        ))}
      </ul>
      {openFile.error && <p role="alert" className="px-5 pb-4 text-sm font-semibold text-red">{openFile.error.message}</p>}
    </section>
  )
}
