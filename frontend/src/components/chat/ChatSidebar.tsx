import { FileText, Shield, MessageSquare, ChevronUp, Pencil, Check, X, User } from 'lucide-react'
import EscalationBadge from '../EscalationBadge'
import { formatOverdue, formatPromiseDate, isPromiseMissed, shownAmounts } from '../format'
import type { useChatPanel } from '../../hooks/useChatPanel'
import { DecidedPaymentProofs } from './PaymentProofs'
import { SettledNotice } from './SettledNotice'
import { SettleConfirmation } from './SettleConfirmation'

// Internal entries, such as settling, were never sent to the client.
function logLabel(entry: { direction: string; type: string }): string {
  if (entry.direction === 'inbound') return '📩 Client Reply'
  if (entry.direction === 'internal') return '📝 Internal note'
  return `📤 ${entry.type}`
}

export function ChatSidebar({ panel }: { panel: ReturnType<typeof useChatPanel> }) {
  const {
    invoiceId,
    NEXT_LEVEL_NAMES,
    STATUS_LABELS,
    editingDetails,
    setEditingDetails,
    editName,
    setEditName,
    editEmail,
    setEditEmail,
    savingDetails,
    editingSender,
    setEditingSender,
    senderName,
    setSenderName,
    senderEmail,
    setSenderEmail,
    senderBusiness,
    setSenderBusiness,
    savingSender,
    chatPaused,
    interrupt,
    agentState,
    communicationLog,
    loading,
    settle,
    sender,
    senderLoaded,
    startEditingSender,
    handleEscalate,
    confirmingSettle,
    setConfirmingSettle,
    settled,
    saveDetails,
    saveSender,
  } = panel
  const promiseMissed = agentState?.status === 'pending' && !!agentState.follow_up_date
    && isPromiseMissed(agentState.follow_up_date, new Date())
  const settleConfirmation = <SettleConfirmation loading={loading} onConfirm={() => { setConfirmingSettle(null); settle() }} onCancel={() => setConfirmingSettle(null)} />
  return (
    <>
      {/* Sidebar: stacks under the conversation below lg */}
      <div className="w-full lg:w-72 lg:flex-shrink-0 space-y-4 lg:overflow-y-auto">
        {/* Invoice Details */}
        <div className="bg-white border border-orange-100/80 rounded-2xl overflow-hidden shadow-sm animate-fade-up">
          <div className="bg-gradient-to-r from-orange-50/90 to-amber-50/40 px-5 py-3 border-b border-orange-100/60 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-[#FF6B35] to-[#FF8F65] flex items-center justify-center shadow-sm">
                <FileText className="w-3 h-3 text-white" />
              </div>
              <h3 className="text-xs font-bold text-body uppercase tracking-widest">Invoice Details</h3>
            </div>
            {agentState && agentState.invoice_id && !editingDetails && (
              <button
                onClick={() => {
                  setEditName(agentState.client_name)
                  setEditEmail(agentState.client_email)
                  setEditingDetails(true)
                }}
                className="text-muted hover:text-coral-text transition-colors p-2.5 -m-2.5 rounded-lg hover:bg-orange-50"
                title="Edit client details" aria-label="Edit client details"
              >
                <Pencil className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
          <div className="p-5">
            {agentState && agentState.invoice_id ? (
              editingDetails ? (
                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-bold text-muted uppercase tracking-widest mb-1">Client Name</label>
                    <input
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className="w-full bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-coral/30 focus:border-coral/50"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-bold text-muted uppercase tracking-widest mb-1">Client Email</label>
                    <input
                      type="email"
                      value={editEmail}
                      onChange={(e) => setEditEmail(e.target.value)}
                      className="w-full bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-coral/30 focus:border-coral/50"
                    />
                  </div>
                  <div className="flex gap-2 pt-1">
                    <button
                      onClick={saveDetails}
                      disabled={savingDetails || !editName.trim() || !editEmail.trim()}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 btn-coral text-xs font-bold rounded-lg py-2"
                    >
                      <Check className="w-3 h-3" />
                      {savingDetails ? 'Saving...' : 'Save'}
                    </button>
                    <button
                      onClick={() => setEditingDetails(false)}
                      className="inline-flex items-center justify-center gap-1 text-muted hover:text-body text-xs font-medium px-3 py-2 rounded-lg hover:bg-gray-50 transition-colors"
                    >
                      <X className="w-3 h-3" />
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <dl className="space-y-3 text-sm">
                  {[
                    ['Client', agentState.client_name],
                    ['Email', agentState.client_email],
                    ['Original', `$${agentState.invoice_amount.toLocaleString('en-US', { minimumFractionDigits: 2 })}`],
                    ['Paid', `$${shownAmounts(agentState).paid.toLocaleString('en-US', { minimumFractionDigits: 2 })}`],
                    ['Balance', `$${shownAmounts(agentState).balance.toLocaleString('en-US', { minimumFractionDigits: 2 })}`],
                    ['Status', STATUS_LABELS[agentState.status] ?? agentState.status],
                    ...(agentState.status === 'pending' && agentState.follow_up_date
                      ? [['Promised by', formatPromiseDate(agentState.follow_up_date)]]
                      : []),
                    ...(agentState.due_date ? [['Due', formatPromiseDate(agentState.due_date)]] : []),
                    ['Overdue', formatOverdue(agentState.days_overdue)],
                    ['Jurisdiction', agentState.jurisdiction],
                  ].map(([label, value]) => (
                    <div key={label} className="flex justify-between items-baseline">
                      <dt className="text-muted text-xs font-semibold uppercase tracking-wider">{label}</dt>
                      <dd className={`font-semibold text-right ${label === 'Promised by' && promiseMissed ? 'text-red' : 'text-ink'}`}>
                        {value}{label === 'Promised by' && promiseMissed && ' (missed)'}
                      </dd>
                    </div>
                  ))}
                </dl>
              )
            ) : (
              <p className="text-muted text-sm font-medium">Send a message to load invoice details.</p>
            )}
          </div>
        </div>

        {/* Sender Details */}
        {agentState && agentState.invoice_id && senderLoaded && (
          <div className="bg-white border border-orange-100/80 rounded-2xl overflow-hidden shadow-sm animate-fade-up" style={{ animationDelay: '30ms' }}>
            <div className="bg-gradient-to-r from-violet-50/70 to-white px-5 py-3 border-b border-violet-100/60 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-violet-500 to-purple-500 flex items-center justify-center shadow-sm">
                  <User className="w-3 h-3 text-white" />
                </div>
                <h3 className="text-xs font-bold text-body uppercase tracking-widest">Sender Details</h3>
              </div>
              {!editingSender && (
                <button
                  onClick={startEditingSender}
                  className="text-muted hover:text-ink transition-colors p-1 rounded-lg hover:bg-tint"
                  title="Edit sender details"
                >
                  <Pencil className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            <div className="p-5">
              {editingSender ? (
                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-bold text-muted uppercase tracking-widest mb-1">Your Name</label>
                    <input
                      value={senderName}
                      onChange={(e) => setSenderName(e.target.value)}
                      className="w-full bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-coral/30 focus:border-coral/50"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-bold text-muted uppercase tracking-widest mb-1">Business Name</label>
                    <input
                      value={senderBusiness}
                      onChange={(e) => setSenderBusiness(e.target.value)}
                      className="w-full bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-coral/30 focus:border-coral/50"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-bold text-muted uppercase tracking-widest mb-1">Your Email</label>
                    <input
                      type="email"
                      value={senderEmail}
                      onChange={(e) => setSenderEmail(e.target.value)}
                      className="w-full bg-gray-50 border border-gray-200 rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-coral/30 focus:border-coral/50"
                    />
                  </div>
                  <div className="flex gap-2 pt-1">
                    <button
                      onClick={saveSender}
                      disabled={savingSender || !senderName.trim()}
                      className="flex-1 inline-flex items-center justify-center gap-1.5 btn-coral text-xs font-bold rounded-lg py-2"
                    >
                      <Check className="w-3 h-3" />
                      {savingSender ? 'Saving...' : 'Save'}
                    </button>
                    <button
                      onClick={() => setEditingSender(false)}
                      className="inline-flex items-center justify-center gap-1 text-muted hover:text-body text-xs font-medium px-3 py-2 rounded-lg hover:bg-gray-50 transition-colors"
                    >
                      <X className="w-3 h-3" />
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <dl className="space-y-3 text-sm">
                  {[
                    ['Name', sender.data?.freelancer_name ?? ''],
                    ['Business', sender.data?.business_name ?? ''],
                    ['Email', sender.data?.freelancer_email ?? ''],
                  ].map(([label, value]) => (
                    <div key={label} className="flex justify-between items-baseline">
                      <dt className="text-muted text-xs font-semibold uppercase tracking-wider">{label}</dt>
                      <dd className="text-ink font-semibold text-right">{value}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </div>
          </div>
        )}

        {/* Escalation Control */}
        <div className="bg-white border border-orange-100/80 rounded-2xl overflow-hidden shadow-sm animate-fade-up" style={{ animationDelay: '60ms' }}>
          <div className="bg-gradient-to-r from-amber-50/70 to-white px-5 py-3 border-b border-amber-100/60 flex items-center gap-2">
            <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-amber-500 to-orange-500 flex items-center justify-center shadow-sm">
              <Shield className="w-3 h-3 text-white" />
            </div>
            <h3 className="text-xs font-bold text-body uppercase tracking-widest">Escalation</h3>
          </div>
          <div className="p-5">
            {agentState && (
              <>
                <div className="mb-4">
                  <EscalationBadge level={agentState.escalation_level} size="md" />
                </div>
                <div className="space-y-2.5 text-xs mb-4">
                  <div className={`flex items-center gap-2.5 font-medium ${agentState.escalation_level >= 1 ? 'text-body' : 'text-muted'}`}>
                    <span className={`w-2.5 h-2.5 rounded-full ${agentState.escalation_level >= 1 ? 'bg-muted' : 'bg-gray-200'}`} />
                    Level 1: Friendly reminders
                  </div>
                  <div className={`flex items-center gap-2.5 font-medium ${agentState.escalation_level >= 2 ? 'text-amber-600' : 'text-muted'}`}>
                    <span className={`w-2.5 h-2.5 rounded-full ${agentState.escalation_level >= 2 ? 'bg-amber' : 'bg-gray-200'}`} />
                    Level 2: Formal demands
                  </div>
                  <div className={`flex items-center gap-2.5 font-medium ${agentState.escalation_level >= 3 ? 'text-rose-600' : 'text-muted'}`}>
                    <span className={`w-2.5 h-2.5 rounded-full ${agentState.escalation_level >= 3 ? 'bg-red' : 'bg-gray-200'}`} />
                    Level 3: Legal action + court filing
                  </div>
                </div>
                {settled ? (
                  <SettledNotice
                    invoiceId={invoiceId}
                    canUndo={agentState.amount_paid < agentState.invoice_amount}
                  />
                ) : (
                <>
                {agentState.escalation_level < 3 && (
                  <button
                    onClick={handleEscalate}
                    disabled={loading || !!interrupt || chatPaused}
                    className="w-full inline-flex items-center justify-center gap-2 btn-coral text-xs font-bold rounded-xl py-2.5 shadow-card"
                  >
                    <ChevronUp className="w-3.5 h-3.5" />
                    Escalate to {NEXT_LEVEL_NAMES[agentState.escalation_level + 1] ?? `Level ${agentState.escalation_level + 1}`}
                  </button>
                )}
                {confirmingSettle === 'sidebar' ? (
                  <div className="mt-2">{settleConfirmation}</div>
                ) : (
                  <button
                    onClick={() => setConfirmingSettle('sidebar')}
                    disabled={loading}
                    className="mt-2 w-full inline-flex items-center justify-center gap-2 border border-line-2 bg-white hover:bg-green-bg disabled:opacity-50 text-green text-xs font-bold rounded-xl py-2.5 transition-colors"
                  >
                    <Check className="w-3.5 h-3.5" />
                    Mark as settled
                  </button>
                )}
                </>
                )}
              </>
            )}
          </div>
        </div>

        {invoiceId && <DecidedPaymentProofs invoiceId={invoiceId} />}

        {/* Communication Log */}
        <div className="bg-white border border-orange-100/80 rounded-2xl overflow-hidden shadow-sm animate-fade-up" style={{ animationDelay: '120ms' }}>
          <div className="bg-gradient-to-r from-teal-50/70 to-white px-5 py-3 border-b border-teal-100/60 flex items-center gap-2">
            <div className="w-6 h-6 rounded-lg bg-gradient-to-br from-teal-500 to-emerald-500 flex items-center justify-center shadow-sm">
              <MessageSquare className="w-3 h-3 text-white" />
            </div>
            <h3 className="text-xs font-bold text-body uppercase tracking-widest">Communication Log</h3>
          </div>
          <div className="p-5">
            {communicationLog.length ? (
              <div className="space-y-3">
                {communicationLog.slice().reverse().map((entry) => {
                  const isInbound = entry.direction === 'inbound'
                  return (
                    <div key={entry.id} className={`text-xs border-l-2 pl-3 py-1.5 ${isInbound ? 'border-ink' : 'border-line-2'}`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className={`font-bold uppercase tracking-wider text-xs ${isInbound ? 'text-ink' : 'text-muted'}`}>
                          {logLabel(entry)}
                        </span>
                        <span className="text-muted text-xs font-medium">
                          {new Date(entry.timestamp).toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                        </span>
                      </div>
                      {entry.subject && (
                        <p className="text-body mt-0.5 font-medium leading-snug">{entry.subject}</p>
                      )}
                    </div>
                  )
                })}
              </div>
            ) : (
              <p className="text-muted text-xs font-medium italic">Communications will appear here as you approve drafts.</p>
            )}
          </div>
        </div>
      </div>
    </>
  )
}
