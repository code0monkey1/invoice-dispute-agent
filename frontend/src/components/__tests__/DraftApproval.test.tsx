import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import DraftApproval from '../DraftApproval';
import type { Interrupt } from '../../types';

const draft = 'Subject: Final notice for INV-1\n\nPlease pay the outstanding balance.';
const notes = [
  'A final notice was previously sent on November 13.',
  'No invoice attachment is included because no invoice file is uploaded.',
];

const interrupt: Interrupt = {
  tool: 'draft_final_notice',
  args: {},
  description: draft,
  notes,
};

describe('DraftApproval notes', () => {
  it('shows delivery and attachment notes separately from the email preview', () => {
    render(
      <DraftApproval interrupt={interrupt} onApprove={vi.fn()} onReject={vi.fn()} loading={false} />,
    );

    for (const note of notes) {
      expect(screen.getByText(note)).toBeVisible();
      expect(screen.getByTestId('draft-preview')).not.toHaveTextContent(note);
    }
    expect(screen.getByTestId('draft-preview')).toHaveTextContent('Final notice for INV-1');
    expect(screen.getByTestId('draft-preview')).toHaveTextContent('Please pay the outstanding balance.');
  });

  it('approves only the email text when read-only notes are present', async () => {
    const onApprove = vi.fn();
    render(<DraftApproval interrupt={interrupt} onApprove={onApprove} onReject={vi.fn()} loading={false} />);

    expect(screen.getByText(notes[0])).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: /approve & send/i }));

    expect(onApprove).toHaveBeenCalledExactlyOnceWith(draft);
  });

  it('keeps notes outside editable fields and the approved edited email', async () => {
    const user = userEvent.setup();
    const onApprove = vi.fn();
    render(<DraftApproval interrupt={interrupt} onApprove={onApprove} onReject={vi.fn()} loading={false} />);

    await user.click(screen.getByRole('button', { name: /edit draft/i }));

    for (const note of notes) {
      expect(screen.getByText(note)).toBeVisible();
      for (const field of screen.getAllByRole('textbox')) {
        expect(field).not.toHaveValue(expect.stringContaining(note));
      }
    }
    const subject = screen.getByDisplayValue('Final notice for INV-1');
    const body = screen.getByDisplayValue('Please pay the outstanding balance.');
    await user.clear(subject);
    await user.type(subject, 'Updated notice for INV-1');
    await user.clear(body);
    await user.type(body, 'Please pay the remaining $1,200 by Friday.');
    await user.click(screen.getByRole('button', { name: /save edits/i }));
    expect(onApprove).not.toHaveBeenCalled();
    expect(screen.getByText(notes[1])).toBeVisible();
    await user.click(screen.getByRole('button', { name: /approve & send/i }));

    expect(onApprove).toHaveBeenCalledExactlyOnceWith(
      'Subject: Updated notice for INV-1\n\nPlease pay the remaining $1,200 by Friday.',
    );
  });

  it('rejects with only the owner reason and never approves the email', async () => {
    const user = userEvent.setup();
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(<DraftApproval interrupt={interrupt} onApprove={onApprove} onReject={onReject} loading={false} />);

    expect(screen.getByText(notes[0])).toBeVisible();
    await user.click(screen.getByRole('button', { name: /^reject$/i }));
    await user.type(screen.getByPlaceholderText(/reason for rejection/i), 'Wait until Monday.');
    await user.click(screen.getByRole('button', { name: /confirm rejection/i }));

    expect(onReject).toHaveBeenCalledExactlyOnceWith('Wait until Monday.');
    expect(onApprove).not.toHaveBeenCalled();
  });

  it('continues to approve existing cards without notes', async () => {
    const onApprove = vi.fn();
    render(
      <DraftApproval
        interrupt={{ tool: 'draft_polite_reminder', args: {}, description: draft }}
        onApprove={onApprove}
        onReject={vi.fn()}
        loading={false}
      />,
    );

    await userEvent.click(screen.getByRole('button', { name: /approve & send/i }));

    expect(onApprove).toHaveBeenCalledExactlyOnceWith(draft);
  });
});

describe('DraftApproval approval treatment', () => {
  it('uses the coral approval button, not green, for draft and payment approvals', () => {
    const { unmount } = render(
      <DraftApproval interrupt={interrupt} onApprove={vi.fn()} onReject={vi.fn()} loading={false} />,
    );
    const approve = screen.getByRole('button', { name: /approve & send/i });
    expect(approve).toHaveClass('btn-coral');
    expect(approve.className).not.toMatch(/emerald|green/);
    unmount();

    render(
      <DraftApproval
        interrupt={{ tool: 'mark_invoice_pending', args: {}, description: '' }}
        onApprove={vi.fn()}
        onReject={vi.fn()}
        loading={false}
      />,
    );
    const confirm = screen.getByRole('button', { name: /confirm/i });
    expect(confirm).toHaveClass('btn-coral');
    expect(confirm.className).not.toMatch(/emerald|green/);
  });
});

describe('DraftApproval preview fidelity', () => {
  it('shows the exact draft text when parsing would drop or reorder part of it', () => {
    const tricky = 'Subject: Hi\n\nPay now.\nBest regards,\nA\nB\nc@d.com\nExtra line one\nExtra line two';
    render(
      <DraftApproval interrupt={{ tool: 'draft_polite_reminder', args: {}, description: tricky }} onApprove={vi.fn()} onReject={vi.fn()} loading={false} />,
    );
    const preview = screen.getByTestId('draft-preview');
    expect(preview).toHaveTextContent('Extra line one');
    expect(preview).toHaveTextContent('Extra line two');
  });
});

describe('DraftApproval promised payment date', () => {
  const promise = (follow_up_date: string): Interrupt =>
    ({ tool: 'mark_invoice_pending', args: { follow_up_date }, description: '' });

  function renderPromise(date: string, onApprove = vi.fn()) {
    render(<DraftApproval interrupt={promise(date)} onApprove={onApprove} onReject={vi.fn()} loading={false} />);
    return onApprove;
  }

  it('shows the full date with its weekday and approves it, without an email unless asked', async () => {
    const onApprove = renderPromise('2100-01-01');
    expect(screen.getByText('Friday, January 1, 2100')).toBeVisible();
    expect(screen.getByRole('checkbox', { name: /email confirming this date/i })).not.toBeChecked();

    await userEvent.click(screen.getByRole('button', { name: /confirm/i }));
    expect(onApprove).toHaveBeenCalledExactlyOnceWith(undefined, { followUpDate: '2100-01-01', confirmByEmail: false });
  });

  it('approves the date the owner changed it to, with the confirmation email when ticked', async () => {
    const onApprove = renderPromise('2100-01-01');
    fireEvent.change(screen.getByLabelText('Payment date'), { target: { value: '2100-01-08' } });
    expect(screen.getByText('Friday, January 8, 2100')).toBeVisible();
    await userEvent.click(screen.getByRole('checkbox', { name: /email confirming this date/i }));
    await userEvent.click(screen.getByRole('button', { name: /confirm/i }));
    expect(onApprove).toHaveBeenCalledExactlyOnceWith(undefined, { followUpDate: '2100-01-08', confirmByEmail: true });
  });

  it('warns about a date that has passed and cannot confirm an empty one', () => {
    renderPromise('2020-01-03');
    expect(screen.getByText(/this date has already passed/i)).toBeVisible();
    fireEvent.change(screen.getByLabelText('Payment date'), { target: { value: '' } });
    expect(screen.getByRole('button', { name: /confirm/i })).toBeDisabled();
  });

  it('starts over when the agent proposes another date', () => {
    const props = { onApprove: vi.fn(), onReject: vi.fn(), loading: false };
    const { rerender } = render(<DraftApproval interrupt={promise('2100-01-01')} {...props} />);
    fireEvent.change(screen.getByLabelText('Payment date'), { target: { value: '2100-01-08' } });
    rerender(<DraftApproval interrupt={promise('2100-02-05')} {...props} />);
    expect(screen.getByLabelText('Payment date')).toHaveValue('2100-02-05');
  });

  it('shows the weekday of a partial payment too', () => {
    render(<DraftApproval interrupt={{ tool: 'record_partial_payment', args: { amount_paid: 50, payment_date: '2026-12-25' }, description: '' }}
      onApprove={vi.fn()} onReject={vi.fn()} loading={false} />);
    expect(screen.getByText(/Friday, December 25, 2026/)).toBeVisible();
  });
});

describe('DraftApproval escalation', () => {
  it('names the current and next level, and confirms or dismisses', async () => {
    const user = userEvent.setup()
    const onApprove = vi.fn(), onReject = vi.fn()
    render(<DraftApproval interrupt={{ tool: 'escalate_dispute', args: {}, description: '' }}
      onApprove={onApprove} onReject={onReject} loading={false} level={1} />)
    expect(screen.getByText('Level: Friendly to Formal')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Confirm/ }))
    await user.click(screen.getByRole('button', { name: /Dismiss/ }))
    expect(onApprove).toHaveBeenCalledOnce()
    expect(onReject).toHaveBeenCalledOnce()
  })
})
