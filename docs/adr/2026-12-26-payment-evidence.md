# Payment details from clients are evidence, and the owner settles

## Status

Accepted, 2026-12-26.

## Context

Clients answer a reminder with a bank receipt as a PDF, or with a transaction ID in the email. Before this change the PDF was ignored, and the agent could only propose marking the invoice as paid from the email text.

The app cannot see the owner's bank account. A receipt can be wrong, reused, for another invoice, or made up, and its text can contain instructions aimed at the model. Settling an invoice that wasn't paid stops the chase.

## Decision

1. **Nothing settles automatically.** Payment details are saved as evidence in the `payment_proofs` table. Only the owner's own request can settle the invoice, record a part payment or mark the money as not received. The owner checks their bank, and the card tells them to.
2. **The model reads, code decides.** One call with no tools returns fields such as amount, date and reference (`src/services/payment_proof_reader.py`). `src/domain/payment_proof.py` checks the amount, transaction reference, invoice number and quoted wording against the text, drops what isn't there, and compares the rest with the invoice.
3. **The agent does not run on a reply that has payment evidence.** Otherwise it could propose its own "mark as paid" beside the evidence card.
4. **An action waiting for approval is withdrawn only when the evidence fits the invoice**, in full or in part. If it is unclear or doesn't match, the owner sees both.
5. **PDFs stay private.** They go in the existing private `invoice-files` bucket under `proofs/<user id>/`. The owner opens them through a link that expires after 5 minutes, on the storage host instead of ours.
6. **Settling can be undone**, unless recorded payments already cover the invoice.

## Alternatives

- **Settle automatically when everything matches.** Rejected by the product owner: a matching receipt shows what the client sent, not that the money arrived.
- **Let the agent read the PDF and propose the payment.** Puts untrusted PDF text into the conversation that has tools, and the comparison with the invoice would depend on the model.
- **Confirm payments through Razorpay, PayPal or a bank feed.** The only real confirmation, but it needs each freelancer to connect an account. Postponed by the product owner.
- **Serve PDFs through our API.** Vercel limits a response to 4.5 MB, and untrusted files would come from the app's own domain.

## Consequences

- The database needs the `payment_proofs` table (`supabase/schema.sql`). Without it, replies go to the agent as before.
- The text of the client's email and PDFs is sent to the model provider (Groq, or Cloudflare when Groq is unavailable), as email text already was.
- Each reply that mentions a payment or has a PDF costs one extra short model call. If it fails, a reply with a PDF still becomes evidence, marked as unchecked.
- Scanned PDFs are not read. The owner opens them. Payments in other currencies are flagged, because invoices have no currency field.
- When the reading or its prompt changes, `python -m evals.payment_proof` must pass, with no false match.
