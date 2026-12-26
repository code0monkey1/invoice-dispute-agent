import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { ChatResponse, Invoice } from '../types'
import { paymentProofsQuery, qk } from './queries'

type Decision = 'settle' | 'record-payment' | 'dismiss'

/** Everything that shows the invoice's status, amounts or log is read again. */
function useRefreshInvoice(invoiceId: string) {
  const qc = useQueryClient()
  return () => Promise.all([
    qc.invalidateQueries({ queryKey: qk.invoice(invoiceId) }),
    qc.invalidateQueries({ queryKey: qk.invoices }),
  ])
}

export function usePaymentProofs(invoiceId: string) {
  const proofs = useQuery(paymentProofsQuery(invoiceId))
  const refresh = useRefreshInvoice(invoiceId)
  const decide = useMutation({
    mutationFn: ({ proofId, decision }: { proofId: string; decision: Decision }) =>
      api.decidePaymentProof(invoiceId, proofId, decision),
    // Also after a failure: it may have been decided in another tab.
    onSettled: refresh,
  })
  const openFile = useMutation({
    mutationFn: async ({ proofId, index }: { proofId: string; index: number }) => {
      // Opened before the request: a browser blocks a tab that opens later than the click.
      const tab = window.open('', '_blank')
      if (tab) tab.opener = null
      try {
        const { url } = await api.getPaymentProofFile(invoiceId, proofId, index)
        if (tab) tab.location.href = url
        else window.location.assign(url)
      } catch (err) {
        tab?.close()
        throw err
      }
    },
  })
  return { proofs: proofs.data ?? [], decide, openFile }
}

export function useReopenInvoice(invoiceId: string) {
  const qc = useQueryClient()
  const refresh = useRefreshInvoice(invoiceId)
  return useMutation({
    mutationFn: () => api.reopen(invoiceId),
    onSuccess: ({ invoice }) => {
      qc.setQueryData<Invoice[]>(qk.invoices, list => list?.map(inv => (inv.id === invoiceId ? { ...inv, ...invoice } : inv)))
      qc.setQueryData<ChatResponse>(qk.conversation(invoiceId), c => c ? { ...c, state: { ...c.state, status: invoice.status } } : c)
    },
    onSettled: refresh,
  })
}
