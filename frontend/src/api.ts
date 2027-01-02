import { clearCache } from './queryClient';

const BASE_URL = import.meta.env.VITE_API_URL || '';

function getAuthHeader(): Record<string, string> {
  const token = localStorage.getItem('invoicechaser_token');
  if (token) {
    return { Authorization: `Bearer ${token}` };
  }
  return {};
}

const FIELD_LABELS: Record<string, string> = {
  invoice_id: 'Invoice number',
  client_name: 'Client name',
  client_email: 'Client email',
  invoice_amount: 'Invoice total',
  amount_paid: 'Amount paid',
  days_overdue: 'Days overdue',
  due_date: 'Due date',
  follow_up_date: 'Payment date',
};

/** The message to show for a failed response: `detail` text, or a readable list for validation errors. */
export function errorMessage(body: string): string {
  try {
    const json = JSON.parse(body);
    if (typeof json.detail === 'string') return json.detail;
    if (Array.isArray(json.detail)) {
      // FastAPI validation errors: [{loc: ['body', 'invoice_amount'], msg: '...'}]
      return json.detail
        .map((d: { loc?: unknown[]; msg?: string }) => {
          const field = String((d.loc ?? []).at(-1) ?? '');
          const label = FIELD_LABELS[field] ?? field;
          return label ? `${label}: ${d.msg ?? 'invalid'}` : (d.msg ?? 'Invalid input');
        })
        .join('. ');
    }
  } catch { /* not JSON, use raw text */ }
  return body;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...getAuthHeader(),
    },
    ...options,
  });
  if (!res.ok) {
    // Only force-logout if a real auth session has expired. For guests (no token)
    // hitting an auth-only endpoint, surface the error to the caller instead of
    // kicking the visitor back to the landing page mid-demo.
    if (res.status === 401 && localStorage.getItem('invoicechaser_token')) {
      localStorage.removeItem('invoicechaser_token');
      localStorage.removeItem('invoicechaser_user');
      await clearCache();
      window.location.href = '/';
    }
    throw new Error(errorMessage(await res.text()) || `Request failed (${res.status}). The server may be unreachable.`);
  }
  return res.json();
}

async function requestForm<T>(path: string, formData: FormData): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      ...getAuthHeader(),
    },
    body: formData,
  });
  if (!res.ok) {
    if (res.status === 401 && localStorage.getItem('invoicechaser_token')) {
      localStorage.removeItem('invoicechaser_token');
      localStorage.removeItem('invoicechaser_user');
      await clearCache();
      window.location.href = '/';
    }
    throw new Error(errorMessage(await res.text()) || `Request failed (${res.status}). The server may be unreachable.`);
  }
  return res.json();
}

export const api = {
  wake: () => request<unknown>('/api/health'),

  // Auth
  getGoogleAuthUrl: () =>
    request<{ url: string }>('/api/auth/google/url'),

  googleCallback: (code: string) =>
    request<{ token: string; user: import('./types').User }>('/api/auth/google/callback', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),

  getMe: () =>
    request<{ user: import('./types').User }>('/api/auth/me'),

  getGmailConnectUrl: () =>
    request<{ url: string }>('/api/auth/gmail/connect-url'),

  // Invoices
  getInvoices: () => request<import('./types').Invoice[]>('/api/invoices'),

  getTraces: (invoiceId: string, before?: string) =>
    request<import('./types').TracesResponse>(
      `/api/invoices/${invoiceId}/traces${before ? `?before=${encodeURIComponent(before)}` : ''}`
    ),

  getHistory: (invoiceId: string) =>
    request<import('./types').ChatResponse>(`/api/invoices/${invoiceId}/history`),

  getConversation: async (invoiceId: string): Promise<import('./types').ChatResponse> => {
    const { summary, state, interrupt, has_history, has_outbound, communication_log, chat_notice, ...metadata } =
      await request<import('./types').ConversationSummary>(`/api/invoices/${invoiceId}/summary`);
    return { messages: [], communications: [], state, interrupt, has_history, has_outbound,
      communication_log, chat_notice, summary, summary_metadata: metadata };
  },

  refreshSummary: (invoiceId: string) =>
    request<import('./types').ConversationSummary>(`/api/invoices/${invoiceId}/summary`, { method: 'POST' }),

  getSummary: (invoiceId: string) =>
    request<import('./types').ConversationSummary>(`/api/invoices/${invoiceId}/summary`),

  updateDetails: (invoiceId: string, data: { client_name?: string; client_email?: string }) =>
    request<{ state: import('./types').AgentState }>(`/api/invoices/${invoiceId}/details`, {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  getSender: (invoiceId: string) =>
    request<{ freelancer_name: string; freelancer_email: string; business_name: string }>(
      `/api/invoices/${invoiceId}/sender`
    ),

  updateSender: (invoiceId: string, data: { freelancer_name?: string; freelancer_email?: string; business_name?: string }) =>
    request<{ freelancer_name: string; freelancer_email: string; business_name: string }>(
      `/api/invoices/${invoiceId}/sender`,
      { method: 'PATCH', body: JSON.stringify(data) }
    ),

  createInvoice: (data: {
    invoice_id: string;
    client_name: string;
    client_email: string;
    invoice_amount: number;
    amount_paid?: number;
    due_date: string;
    jurisdiction: string;
  }) =>
    request<import('./types').InvoiceCreateResponse>('/api/invoices', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  parseInvoiceFile: (file: File) => {
    const form = new FormData();
    form.append('file', file);
    return requestForm<import('./types').ParsedInvoiceResponse>('/api/invoices/parse', form);
  },

  createInvoiceFromUpload: (file: File, data: {
    invoice_id: string;
    client_name: string;
    client_email: string;
    invoice_amount: number;
    amount_paid?: number;
    due_date: string;
    jurisdiction: string;
  }) => {
    const form = new FormData();
    form.append('file', file);
    form.append('metadata', JSON.stringify(data));
    return requestForm<import('./types').InvoiceCreateResponse>('/api/invoices/upload', form);
  },

  chat: (thread_id: string, message: string) =>
    request<import('./types').ChatResponse>('/api/chat?include_history=false', {
      method: 'POST',
      body: JSON.stringify({ thread_id, message }),
    }),

  settle: (invoice_id: string) =>
    request<{ invoice: import('./types').Invoice }>(`/api/invoices/${invoice_id}/settle`, {
      method: 'POST',
    }),

  reopen: (invoice_id: string) =>
    request<{ invoice: import('./types').Invoice }>(`/api/invoices/${invoice_id}/reopen`, { method: 'POST' }),

  getPaymentProofs: async (invoice_id: string) =>
    (await request<{ proofs: import('./types').PaymentProof[] }>(`/api/invoices/${invoice_id}/payment-proofs`)).proofs,

  getPaymentProofFile: (invoice_id: string, proof_id: string, index: number) =>
    request<{ url: string }>(`/api/invoices/${invoice_id}/payment-proofs/${proof_id}/files/${index}`),

  decidePaymentProof: (invoice_id: string, proof_id: string, decision: 'settle' | 'record-payment' | 'dismiss') =>
    request<unknown>(`/api/invoices/${invoice_id}/payment-proofs/${proof_id}/${decision}`, { method: 'POST' }),

  escalate: (invoice_id: string) =>
    request<import('./types').ChatResponse>(`/api/invoices/${invoice_id}/escalate?include_history=false`, {
      method: 'POST',
    }),

  resume: (
    invoice_id: string,
    decision: string,
    message?: string,
    follow_up_date?: string
  ) =>
    request<import('./types').ChatResponse>(
      `/api/invoices/${invoice_id}/resume?include_history=false`,
      {
        method: 'POST',
        body: JSON.stringify({ decision, message, follow_up_date }),
      }
    ),

  // Invoice Generator
  getSenderProfile: () =>
    request<import('./types').SenderProfile>('/api/users/me/sender-profile'),

  updateSenderProfile: (data: Partial<import('./types').SenderProfile>) =>
    request<import('./types').SenderProfile>('/api/users/me/sender-profile', {
      method: 'PATCH',
      body: JSON.stringify(data),
    }),

  createGeneratedInvoice: (data: import('./types').GenerateInvoiceRequest) =>
    request<import('./types').Invoice>('/api/invoices/generated', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  uploadGeneratedInvoicePdf: (blob: Blob, invoiceId: string) => {
    const form = new FormData();
    const file_name = `${invoiceId}.pdf`;
    form.append('file', new File([blob], file_name, { type: 'application/pdf' }));
    form.append('invoice_id', invoiceId);
    return requestForm<{ storage_path: string; file_name: string; file_size: number }>(
      '/api/invoices/generated/upload',
      form,
    );
  },
};
