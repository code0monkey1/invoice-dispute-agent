import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { DecidedPaymentProofs, PaymentProofs } from '../chat/PaymentProofs';
import { SettledNotice } from '../chat/SettledNotice';
import { withQueryClient } from '../../test/queryClient';
import type { PaymentProof } from '../../types';

const api = vi.hoisted(() => ({
  getPaymentProofs: vi.fn(),
  getPaymentProofFile: vi.fn(),
  decidePaymentProof: vi.fn(),
  reopen: vi.fn(),
}));
vi.mock('../../api', () => ({ api }));

function proof(overrides: Partial<PaymentProof> = {}): PaymentProof {
  return {
    id: 'p1', status: 'waiting', verdict: 'matches',
    checks: [
      { id: 'amount', result: 'ok', text: 'The amount, $1,200.00, is exactly what is owed.' },
      { id: 'date', result: 'missing', text: 'No payment date is given.' },
    ],
    amount: 1200, currency: 'USD', paid_on: null, reference: 'TXN-88', email_subject: 'Re: Invoice',
    email_text: 'We paid today.', files: [{ name: 'receipt.pdf', size: 900, available: true }],
    created_at: null, decided_at: null, ...overrides,
  };
}

beforeEach(() => {
  vi.resetAllMocks();
  api.decidePaymentProof.mockResolvedValue({});
});

describe('PaymentProofs', () => {
  it('shows what matched and what is missing, and settles nothing by itself', async () => {
    api.getPaymentProofs.mockResolvedValue([proof()]);
    render(<PaymentProofs invoiceId="inv-1" />, { wrapper: withQueryClient() });

    expect(await screen.findByRole('heading', { name: /details match this invoice/i })).toBeInTheDocument();
    expect(screen.getByText(/exactly what is owed/)).toBeInTheDocument();
    expect(screen.getByLabelText('Check this')).toBeInTheDocument();
    expect(screen.getByText(/the app can't see your bank/i)).toBeInTheDocument();
    expect(api.decidePaymentProof).not.toHaveBeenCalled();
  });

  it.each([
    ['matches', /mark as settled/i, 'settle'],
    ['mismatch', /mark as settled/i, 'settle'],
    ['partial', /record \$500/i, 'record-payment'],
    ['matches', /not received/i, 'dismiss'],
  ] as const)('sends the owner\'s decision on %s details: %s', async (verdict, button, decision) => {
    api.getPaymentProofs.mockResolvedValue([proof({ verdict, amount: verdict === 'partial' ? 500 : 1200 })]);
    render(<PaymentProofs invoiceId="inv-1" />, { wrapper: withQueryClient() });

    await userEvent.click(await screen.findByRole('button', { name: button }));
    expect(api.decidePaymentProof).toHaveBeenCalledExactlyOnceWith('inv-1', 'p1', decision);
  });

  it('says why a decision failed', async () => {
    api.getPaymentProofs.mockResolvedValue([proof()]);
    api.decidePaymentProof.mockRejectedValue(new Error('You have already decided on these payment details.'));
    render(<PaymentProofs invoiceId="inv-1" />, { wrapper: withQueryClient() });

    await userEvent.click(await screen.findByRole('button', { name: /mark as settled/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already decided');
  });

  it('opens the PDF in a new tab through a fresh link', async () => {
    const tab = { opener: window, location: { href: '' }, close: vi.fn() };
    const open = vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window);
    api.getPaymentProofs.mockResolvedValue([proof()]);
    api.getPaymentProofFile.mockResolvedValue({ url: 'https://files.example/receipt' });
    render(<PaymentProofs invoiceId="inv-1" />, { wrapper: withQueryClient() });

    await userEvent.click(await screen.findByRole('button', { name: /open receipt\.pdf/i }));
    await waitFor(() => expect(tab.location.href).toBe('https://files.example/receipt'));
    expect(tab.opener).toBeNull();
    open.mockRestore();
  });

  it('closes the new tab when the link fails', async () => {
    const tab = { opener: window, location: { href: '' }, close: vi.fn() };
    const open = vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window);
    api.getPaymentProofs.mockResolvedValue([proof()]);
    api.getPaymentProofFile.mockRejectedValue(new Error('No such file.'));
    render(<PaymentProofs invoiceId="inv-1" />, { wrapper: withQueryClient() });

    await userEvent.click(await screen.findByRole('button', { name: /open receipt\.pdf/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent('No such file.');
    expect(tab.close).toHaveBeenCalled();
    open.mockRestore();
  });

  it('keeps decided details as evidence, and out of the waiting list', async () => {
    api.getPaymentProofs.mockResolvedValue([proof({ status: 'accepted' })]);
    render(<><PaymentProofs invoiceId="inv-1" /><DecidedPaymentProofs invoiceId="inv-1" /></>, { wrapper: withQueryClient() });

    expect(await screen.findByText('You settled the invoice on this')).toBeInTheDocument();
    expect(screen.getByText('1,200.00 USD, reference TXN-88')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /mark as settled/i })).not.toBeInTheDocument();
  });
});

describe('SettledNotice', () => {
  it('undoes a settlement', async () => {
    api.reopen.mockResolvedValue({ invoice: { status: 'active' } });
    render(<SettledNotice invoiceId="inv-1" canUndo />, { wrapper: withQueryClient() });
    await userEvent.click(screen.getByRole('button', { name: /undo/i }));
    expect(api.reopen).toHaveBeenCalledExactlyOnceWith('inv-1');
  });

  it('offers no undo when recorded payments cover the invoice', () => {
    render(<SettledNotice invoiceId="inv-1" canUndo={false} />, { wrapper: withQueryClient() });
    expect(screen.queryByRole('button', { name: /undo/i })).not.toBeInTheDocument();
  });
});
