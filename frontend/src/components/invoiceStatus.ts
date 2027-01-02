import type { Invoice } from '../types'
import { formatPromiseDate, isPromiseMissed } from './format'

// What the agent is doing with an invoice, in the user's terms. `you` is the
// only kind that needs the user, and the dashboard colours it orange.
// `promised` means the client agreed to pay by a date (status "pending"), and
// `missed` that the date has passed, which the dashboard colours red.
export type InvoiceStatusKind = 'you' | 'agent' | 'client' | 'promised' | 'missed' | 'paid'

export interface InvoiceStatus {
  kind: InvoiceStatusKind
  label: string
  /** The missed promise, when something more pressing is the label. */
  missed?: string
}

const DRAFT_LABELS: Record<string, string> = {
  draft_polite_reminder: 'Friendly reminder ready for you',
  draft_formal_demand_letter: 'Formal demand ready for you',
  draft_final_notice: 'Final notice ready for you',
  draft_missed_promise_followup: 'Missed promise follow-up ready for you',
  draft_payment_date_confirmation: 'Payment date email ready for you',
  draft_invoice_delivery_email: 'Invoice email ready for you',
  mark_invoice_paid: 'Payment update to confirm',
  record_partial_payment: 'Payment update to confirm',
  mark_invoice_pending: 'Status change to confirm',
  escalate_dispute: 'Escalation to confirm',
}

function promiseStatus(invoice: Invoice, today: Date): InvoiceStatus {
  const date = invoice.follow_up_date
  if (!date) return { kind: 'promised', label: 'Client promised to pay' }
  if (isPromiseMissed(date, today)) return { kind: 'missed', label: `Promise missed (${formatPromiseDate(date)})` }
  return { kind: 'promised', label: `Promised to pay by ${formatPromiseDate(date)}` }
}

export function invoiceStatus(invoice: Invoice, today: Date = new Date()): InvoiceStatus {
  const status = currentStatus(invoice, today)
  if (invoice.status !== 'pending' || status.kind === 'missed') return status
  const promise = promiseStatus(invoice, today)
  return promise.kind === 'missed' ? { ...status, missed: promise.label } : status
}

function currentStatus(invoice: Invoice, today: Date): InvoiceStatus {
  if (invoice.status === 'paid') return { kind: 'paid', label: 'Settled' }

  // Before any waiting draft: chasing a client who has shown a payment is the worse mistake.
  if (invoice.payment_proof_waiting) return { kind: 'you', label: 'Payment details to check' }

  if (invoice.awaiting_approval) {
    const label = (invoice.pending_action && DRAFT_LABELS[invoice.pending_action]) || 'Draft ready for you'
    return { kind: 'you', label }
  }

  const history = invoice.communication_history ?? []
  const last = history[history.length - 1]
  const lastDirection = invoice.last_communication_direction ?? last?.direction
  if (lastDirection === 'inbound') return { kind: 'client', label: 'Client replied' }
  if (invoice.status === 'pending') return promiseStatus(invoice, today)
  if (lastDirection === 'outbound') return { kind: 'agent', label: 'Waiting for the client' }
  return { kind: 'agent', label: 'Agent is preparing the first email' }
}
