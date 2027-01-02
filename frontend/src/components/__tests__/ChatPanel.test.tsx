import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ChatPanel from '../ChatPanel';
import type { AgentState, CommLogEntry, Message, SupabaseCommEntry } from '../../types';
import { withQueryClient } from '../../test/queryClient';

const mocks = vi.hoisted(() => ({
  sendMessage: vi.fn(),
  escalate: vi.fn(),
  settle: vi.fn(),
  approve: vi.fn(),
  reject: vi.fn(),
  edit: vi.fn(),
  initMessages: vi.fn(),
  refreshHistory: vi.fn(),
  viewHistory: vi.fn(),
  hideHistory: vi.fn(),
  retryHistory: vi.fn(),
  hookState: {} as {
    messages: Message[];
    interrupt: null | {
      tool: string;
      args: Record<string, unknown>;
      description: string;
    };
    agentState: AgentState;
    communications: SupabaseCommEntry[];
    communicationLog: CommLogEntry[];
    loading: boolean;
    lastEmailSent: null | { sent: boolean; id?: string; status?: string; note?: string };
    historyLoaded?: boolean;
    summary?: string | null;
    hasHistory?: boolean;
    fullHistoryVisible?: boolean;
    fullHistoryLoading?: boolean;
    fullHistoryError?: boolean;
    error: null;
  },
}));

const baseState: AgentState = {
  escalation_level: 1,
  client_name: 'Acme Corp',
  client_email: 'ap@acme.example',
  invoice_amount: 1200,
  amount_paid: 0,
  balance_due: 1200,
  invoice_id: 'INV-1',
  days_overdue: 0,
  jurisdiction: 'California',
  status: 'active',
  communication_history: [],
};

vi.mock('../../hooks/useChat', () => ({
  useChat: () => ({
    ...mocks.hookState,
    sendMessage: mocks.sendMessage,
    escalate: mocks.escalate,
    settle: mocks.settle,
    approve: mocks.approve,
    reject: mocks.reject,
    edit: mocks.edit,
    initMessages: mocks.initMessages,
    refreshHistory: mocks.refreshHistory,
    viewHistory: mocks.viewHistory,
    hideHistory: mocks.hideHistory,
    retryHistory: mocks.retryHistory,
  }),
}));

vi.mock('../../api', () => ({
  api: {
    getSender: vi.fn().mockResolvedValue({
      freelancer_name: 'Owner',
      freelancer_email: 'owner@example.com',
      business_name: 'Owner LLC',
    }),
    updateDetails: vi.fn(),
    updateSender: vi.fn(),
    getPaymentProofs: vi.fn().mockResolvedValue([]),
    getTraces: vi.fn().mockResolvedValue({ runs: [], next_before: null }),
  },
}));

function renderChat() {
  return render(
    <MemoryRouter initialEntries={['/invoice/inv-storage-id']}>
      <Routes>
        <Route path="/invoice/:invoiceId" element={<ChatPanel />} />
        <Route path="/" element={<div />} />
      </Routes>
    </MemoryRouter>,
    { wrapper: withQueryClient() },
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  Element.prototype.scrollIntoView = vi.fn();
  mocks.hookState = {
    historyLoaded: true,
    messages: [],
    interrupt: null,
    agentState: baseState,
    communications: [],
    communicationLog: [],
    loading: false,
    lastEmailSent: null,
    error: null,
  };
});

describe('ChatPanel while the chat is unavailable', () => {
  const notice = 'Your chat and approvals are temporarily unavailable.';

  it('keeps the invoice visible, pauses sending and keeps typed text', async () => {
    const user = userEvent.setup();
    Object.assign(mocks.hookState, { chatNotice: notice, hasHistory: true, summary: 'The client promised to pay.' });
    renderChat();

    expect(screen.getByText(notice)).toBeInTheDocument();
    expect(screen.getByText('The client promised to pay.')).toBeInTheDocument();
    expect(screen.getAllByText(/Acme/).length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: /write next escalation email/i })).toBeDisabled();
    expect(screen.getByRole('button', { name: /end dispute/i })).toBeEnabled();

    const input = screen.getByPlaceholderText('Type your message...');
    await user.type(input, 'Any news?{Enter}');
    expect(mocks.sendMessage).not.toHaveBeenCalled();
    expect(input).toHaveValue('Any news?');
  });

  it('gives the text back when a message could not be sent', async () => {
    const user = userEvent.setup();
    mocks.hookState.hasHistory = true;
    mocks.sendMessage.mockResolvedValueOnce(false);
    renderChat();

    const input = screen.getByPlaceholderText('Type your message...');
    await user.type(input, 'Any news?{Enter}');
    expect(mocks.sendMessage).toHaveBeenCalledWith('Any news?');
    await waitFor(() => expect(input).toHaveValue('Any news?'));
  });
});

describe('ChatPanel first-open invoice actions', () => {
  it('shows invoice delivery and invoice chat buttons for a new invoice', async () => {
    renderChat();

    expect(await screen.findByRole('button', { name: /create invoice email draft/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /chat about this invoice/i })).toBeInTheDocument();
  });

  it('waits for real history before offering the first email', async () => {
    // Details shown from the dashboard row; the thread itself hasn't loaded yet.
    mocks.hookState.historyLoaded = false;
    renderChat();

    expect(await screen.findByText('Acme Corp', { selector: 'dd' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /create invoice email draft/i })).not.toBeInTheDocument();
  });

  it('clicking delivery draft asks the agent for a first invoice email', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /create invoice email draft/i }));

    expect(mocks.sendMessage).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage.mock.calls[0][0]).toMatch(/first invoice delivery email/i);
  });

  it('chat button focuses invoice-scoped input', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /chat about this invoice/i }));

    const input = screen.getByPlaceholderText(/ask about this invoice/i);
    expect(input).toHaveFocus();
  });

  it('hides first-open actions while a draft interrupt is pending', () => {
    mocks.hookState.interrupt = {
      tool: 'draft_invoice_delivery_email',
      args: {},
      description: 'Subject: Invoice INV-1\n\nPlease see the attached invoice.',
    };

    renderChat();

    expect(screen.queryByRole('button', { name: /create invoice email draft/i })).not.toBeInTheDocument();
    expect(screen.getByText(/review before this is sent/i)).toBeInTheDocument();
  });

  it('hides first-open actions after an outbound communication exists', async () => {
    mocks.hookState.communications = [{
      id: 1,
      invoice_id: 'inv-storage-id',
      type: 'Invoice Delivery',
      subject: 'Invoice INV-1',
      content: 'Sent',
      direction: 'outbound',
      timestamp: new Date().toISOString(),
    }];

    renderChat();

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /create invoice email draft/i })).not.toBeInTheDocument();
    });
  });

  it('lists sent emails in the communication log without opening the history', () => {
    mocks.hookState.communicationLog = [{
      id: 1, type: 'Polite Reminder', subject: 'Friendly Reminder - INV-1', direction: 'outbound', timestamp: '2026-12-23T19:17:45Z',
    }];

    renderChat();

    expect(screen.getByText('Friendly Reminder - INV-1')).toBeInTheDocument();
    expect(screen.queryByText(/communications will appear here/i)).not.toBeInTheDocument();
  });

  it('shows settling as an internal note, not as an email to the client', () => {
    mocks.hookState.communicationLog = [{
      id: 2, type: 'invoice_settled', subject: 'Marked as settled', direction: 'internal', timestamp: '2026-12-25T16:38:00Z',
    }];

    renderChat();

    expect(screen.getByText('📝 Internal note')).toBeInTheDocument();
    expect(screen.getByText('Marked as settled')).toBeInTheDocument();
    expect(screen.queryByText(/invoice_settled|📤/i)).not.toBeInTheDocument();
  });

  it('hides first-open actions after chat messages exist', () => {
    mocks.hookState.messages = [
      { type: 'HumanMessage', content: 'What is this invoice for?' },
      { type: 'AIMessage', content: 'This invoice is for design work.' },
    ];

    renderChat();

    expect(screen.queryByRole('button', { name: /create invoice email draft/i })).not.toBeInTheDocument();
    expect(screen.getByText(/this invoice is for design work/i)).toBeInTheDocument();
  });
});


describe('ChatPanel quick actions', () => {
  const QUICK_ACTIONS = [/give me a summary/i, /write next escalation email/i, /end dispute/i];

  // Past first open: the conversation has started.
  beforeEach(() => {
    mocks.hookState.messages = [
      { type: 'HumanMessage', content: 'Has the client paid?' },
      { type: 'AIMessage', content: 'Not yet.' },
    ];
  });

  it('shows summary, next email and end dispute above the input once the chat has started', async () => {
    renderChat();

    for (const name of QUICK_ACTIONS) {
      expect(await screen.findByRole('button', { name })).toBeEnabled();
    }
  });

  it('is hidden on first open, where the first-open actions show instead', async () => {
    mocks.hookState.messages = [];
    renderChat();

    await screen.findByRole('button', { name: /create invoice email draft/i });
    for (const name of QUICK_ACTIONS) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });

  it('is hidden once the invoice is settled', async () => {
    mocks.hookState.agentState = { ...baseState, status: 'paid' };
    renderChat();

    await screen.findByText(/settled\. the agent has stopped/i);
    for (const name of QUICK_ACTIONS) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });

  it('asks the agent for an invoice summary in chat', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /give me a summary/i }));

    expect(mocks.sendMessage).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage.mock.calls[0][0]).toMatch(/summary/i);
    expect(mocks.sendMessage.mock.calls[0][0]).toMatch(/invoice/i);
    expect(mocks.escalate).not.toHaveBeenCalled();
    expect(mocks.settle).not.toHaveBeenCalled();
  });

  it('writes the next escalation email by escalating, not by asking in chat', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /write next escalation email/i }));

    expect(mocks.escalate).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it('disables the next escalation email at Legal and says why', async () => {
    mocks.hookState.agentState = { ...baseState, escalation_level: 3 };
    renderChat();

    const button = await screen.findByRole('button', { name: /write next escalation email/i });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('title', expect.stringMatching(/highest level/i));
  });

  it('ends the dispute only after confirming', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /end dispute/i }));
    expect(mocks.settle).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /yes, settled/i }));
    expect(mocks.settle).toHaveBeenCalledTimes(1);
  });

  it('leaves the dispute open when ending it is cancelled', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /end dispute/i }));
    await user.click(screen.getByRole('button', { name: /cancel/i }));

    expect(mocks.settle).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /end dispute/i })).toBeInTheDocument();
  });

  it('disables every quick action while the agent is working', async () => {
    mocks.hookState.loading = true;
    renderChat();

    for (const name of QUICK_ACTIONS) {
      expect(await screen.findByRole('button', { name })).toBeDisabled();
    }
  });

  it('disables every quick action while a draft waits for approval', async () => {
    mocks.hookState.interrupt = {
      tool: 'draft_polite_reminder',
      args: {},
      description: 'Subject: Reminder\n\nJust a friendly reminder.',
    };
    renderChat();

    for (const name of QUICK_ACTIONS) {
      expect(await screen.findByRole('button', { name })).toBeDisabled();
    }
  });
});


describe('ChatPanel escalation', () => {
  it('escalates directly instead of asking the agent in chat', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /escalate to formal/i }));

    expect(mocks.escalate).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it('offers no escalation once the invoice is at Legal', async () => {
    mocks.hookState.agentState = { ...baseState, escalation_level: 3 };
    renderChat();

    await screen.findByRole('button', { name: /chat about this invoice/i });
    expect(screen.queryByRole('button', { name: /escalate to/i })).not.toBeInTheDocument();
  });
});


describe('ChatPanel settling', () => {
  it('marks the invoice as settled after confirming', async () => {
    const user = userEvent.setup();
    renderChat();

    await user.click(await screen.findByRole('button', { name: /mark as settled/i }));
    expect(mocks.settle).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /yes, settled/i }));
    expect(mocks.settle).toHaveBeenCalledTimes(1);
  });

  it('shows a settled invoice as finished, with nothing left to escalate or settle', async () => {
    mocks.hookState.agentState = { ...baseState, status: 'paid' };
    renderChat();

    expect(await screen.findByText(/settled\. the agent has stopped/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /escalate to/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /mark as settled/i })).not.toBeInTheDocument();
  });

  it('shows a settled invoice as paid in full, whatever payments were recorded', async () => {
    mocks.hookState.agentState = { ...baseState, status: 'paid', amount_paid: 100, balance_due: 1100 };
    renderChat();

    expect((await screen.findByText('Paid')).nextElementSibling).toHaveTextContent('$1,200.00');
    expect(screen.getByText('Balance').nextElementSibling).toHaveTextContent('$0.00');
  });

  it('shows the recorded payments of an open invoice', async () => {
    mocks.hookState.agentState = { ...baseState, amount_paid: 100, balance_due: 1100 };
    renderChat();

    expect((await screen.findByText('Paid')).nextElementSibling).toHaveTextContent('$100.00');
    expect(screen.getByText('Balance').nextElementSibling).toHaveTextContent('$1,100.00');
  });
});


describe('ChatPanel email send result', () => {
  it('explains why nothing was sent in demo mode', async () => {
    mocks.hookState.lastEmailSent = {
      sent: false,
      status: 'demo',
      note: "You're in the demo, so nothing was sent. Connect Gmail to send emails for real.",
    };
    renderChat();
    expect(await screen.findByText(/you're in the demo, so nothing was sent/i)).toBeInTheDocument();
  });

  it('confirms a sent email with the recipient', async () => {
    mocks.hookState.lastEmailSent = { sent: true, id: 'msg-1', status: 'sent', note: 'Sent from your Gmail.' };
    renderChat();
    expect(await screen.findByText(/sent to ap@acme.example/i)).toBeInTheDocument();
  });
});


describe('ChatPanel trace tab', () => {
  it('starts on the chat and switches to the agent trace and back', async () => {
    const user = userEvent.setup();
    renderChat();

    const chatTab = screen.getByRole('tab', { name: /chat/i });
    const traceTab = screen.getByRole('tab', { name: /trace/i });
    expect(chatTab).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByPlaceholderText(/type your message|ask about this invoice/i)).toBeInTheDocument();

    await user.click(traceTab);
    expect(traceTab).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByText(/no agent runs yet/i)).toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/type your message/i)).not.toBeInTheDocument();

    await user.click(chatTab);
    expect(screen.getByPlaceholderText(/type your message|ask about this invoice/i)).toBeInTheDocument();
  });

  it('keeps an approval card reachable: the chat tab shows when a draft is waiting', async () => {
    mocks.hookState.interrupt = { tool: 'draft_polite_reminder', args: {}, description: 'Subject: Reminder\n\nHi' };
    const user = userEvent.setup();
    renderChat();
    await user.click(screen.getByRole('tab', { name: /trace/i }));
    expect(screen.getByRole('tab', { name: /chat/i })).toHaveTextContent(/1 waiting/i);
  });
});


describe('summary first with optional conversation history', () => {
  it('keeps a pending email card and its notes actionable while full history is hidden', async () => {
    const draft = 'Subject: Final notice for INV-1\n\nPlease pay the outstanding balance.';
    const pending = {
      tool: 'draft_final_notice',
      args: {},
      description: draft,
      notes: ['No invoice attachment is included because no invoice file is uploaded.'],
    };
    mocks.hookState.interrupt = pending;
    mocks.hookState.hasHistory = true;
    mocks.hookState.fullHistoryVisible = false;
    renderChat();

    expect(screen.getByRole('button', { name: 'View conversation history' })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByText(pending.notes[0])).toBeVisible();
    expect(screen.getByRole('button', { name: /edit draft/i })).toBeEnabled();
    expect(screen.getByRole('button', { name: /^reject$/i })).toBeEnabled();
    await userEvent.click(screen.getByRole('button', { name: /approve & send/i }));

    expect(mocks.approve).toHaveBeenCalledExactlyOnceWith(draft);
    expect(mocks.viewHistory).not.toHaveBeenCalled();
  });

  it('shows the saved summary and only requests history when selected', async () => {
    mocks.hookState.summary = 'The client **promised payment** tomorrow.';
    mocks.hookState.hasHistory = true;
    renderChat();
    expect(screen.getByText('promised payment').tagName).toBe('STRONG');
    expect(mocks.viewHistory).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole('button', { name: 'View conversation history' }));
    expect(mocks.viewHistory).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it('offers retry for explicitly requested history without regenerating summary', async () => {
    mocks.hookState.hasHistory = true;
    mocks.hookState.fullHistoryVisible = true;
    mocks.hookState.fullHistoryError = true;
    renderChat();
    await userEvent.click(screen.getByRole('button', { name: 'Retry history' }));
    expect(mocks.retryHistory).toHaveBeenCalledTimes(1);
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });
});

describe('confirming a promised payment date', () => {
  const askForEmail = /confirming the payment date/i;

  async function confirmDate({ email }: { email: boolean }) {
    mocks.hookState.interrupt = { tool: 'mark_invoice_pending', args: { follow_up_date: '2100-01-01' }, description: '' };
    renderChat();
    if (email) await userEvent.click(screen.getByRole('checkbox', { name: /email confirming this date/i }));
    await userEvent.click(screen.getByRole('button', { name: /^confirm$/i }));
    expect(mocks.approve).toHaveBeenCalledExactlyOnceWith(undefined, '2100-01-01');
  }

  it('drafts no email unless the owner asked for one', async () => {
    mocks.approve.mockResolvedValue(true);
    await confirmDate({ email: false });
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it('drafts the email for approval once the date is saved', async () => {
    mocks.approve.mockResolvedValue(true);
    await confirmDate({ email: true });
    await waitFor(() => expect(mocks.sendMessage).toHaveBeenCalledExactlyOnceWith(expect.stringMatching(askForEmail)));
  });

  it('drafts no email about a date that was not saved', async () => {
    mocks.approve.mockResolvedValue(false);
    await confirmDate({ email: true });
    expect(mocks.sendMessage).not.toHaveBeenCalled();
  });

  it('shows the confirmation email as a card to approve, never approving it alone', () => {
    mocks.hookState.interrupt = { tool: 'draft_payment_date_confirmation', args: {}, description: 'Subject: Payment date for Invoice #INV-1\n\nHi' };
    renderChat();
    expect(screen.getByRole('button', { name: /approve & send/i })).toBeVisible();
    expect(mocks.approve).not.toHaveBeenCalled();
  });

  it('lists the due date and how late the invoice is', () => {
    mocks.hookState.agentState = { ...baseState, due_date: '2026-12-25', days_overdue: 1 };
    renderChat();
    expect(screen.getByText('Dec 25, 2026')).toBeVisible();
    expect(screen.getByText('1 day')).toBeVisible();
  });
});

describe('ChatPanel approvals', () => {
  it.each(['escalate_dispute', 'some_future_tool'])('shows a card for %s and never approves it by itself', async (tool) => {
    mocks.hookState.interrupt = { tool, args: {}, description: 'Please review' };
    renderChat();

    expect(await screen.findByRole('button', { name: /Confirm|Approve/ })).toBeVisible();
    expect(mocks.approve).not.toHaveBeenCalled();
  });
});
