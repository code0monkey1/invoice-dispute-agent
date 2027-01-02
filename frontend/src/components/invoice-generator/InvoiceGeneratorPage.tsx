import { useState, useCallback, useMemo, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { qk } from '../../hooks/queries';
import { pdf } from '@react-pdf/renderer';
import { useSenderProfile } from '../../hooks/useSenderProfile';
import { useInvoiceGeneratorForm } from '../../hooks/useInvoiceGeneratorForm';
import { InvoiceGeneratorForm } from './InvoiceGeneratorForm';
import { TemplatePicker } from './TemplatePicker';
import { PDFPreview } from './PDFPreview';
import { computeTotals } from './pdf/shared/computeTotals';
import { getTemplate } from './pdf';
import { useInvoiceFiles } from '../../hooks/useInvoiceFiles';
import type { InvoiceData, SenderProfile, LineItem, TemplateId } from '../../types';

function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(t);
  }, [value, delayMs]);
  return debounced;
}

const today = () => new Date().toISOString().slice(0, 10);
const addDays = (iso: string, days: number) => {
  const d = new Date(iso);
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
};

function seed(sender: SenderProfile): InvoiceData {
  return {
    sender,
    client: { name: '', email: '' },
    meta: {
      invoice_number: `INV-${new Date().getFullYear()}-001`,
      issue_date: today(),
      due_date: addDays(today(), 14),
      currency: 'USD',
    },
    line_items: [{ description: '', quantity: 1, unit_price_cents: 0 }],
    template: 'modern',
  };
}

export function InvoiceGeneratorPage() {
  const navigate = useNavigate();
  const { saveGenerated } = useInvoiceFiles();
  const queryClient = useQueryClient();
  const { profile, loading: loadingProfile, save: saveProfile } = useSenderProfile();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const initial = useMemo(() => seed(profile), [profile]);
  const { data, errors, isValid, setField, setLineItems, setData } = useInvoiceGeneratorForm(initial);

  // Throttle PDF generation while typing.
  const previewData = useDebouncedValue(data, 400);

  useEffect(() => {
    if (!loadingProfile) setData(seed(profile));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadingProfile]);

  const setSender = useCallback((next: SenderProfile) => {
    setField('sender', next);
  }, [setField]);

  const setTemplate = useCallback((next: TemplateId) => {
    setField('template', next);
  }, [setField]);

  const setLineItemsCb = useCallback((items: LineItem[]) => {
    setLineItems(items);
  }, [setLineItems]);

  const buildBlob = useCallback(async (): Promise<Blob> => {
    const { Component } = getTemplate(data.template);
    return await pdf(<Component data={data} />).toBlob();
  }, [data]);

  const triggerDownload = (blob: Blob, filename: string) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const onDownload = useCallback(async () => {
    setError(null);
    try {
      const blob = await buildBlob();
      triggerDownload(blob, `${data.meta.invoice_number}.pdf`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [buildBlob, data.meta.invoice_number]);

  const onSaveAndDownload = useCallback(async () => {
    setError(null);
    setSubmitting(true);
    try {
      await saveProfile(data.sender).catch(() => { /* non-blocking */ });

      const blob = await buildBlob();
      const totals = computeTotals(data);
      const { invoice, fileName } = await saveGenerated(blob, {
        invoice_id: data.meta.invoice_number,
        client_name: data.client.name,
        client_email: data.client.email,
        invoice_amount_cents: totals.total_cents,
        due_date: data.meta.due_date,
        jurisdiction: undefined,
      });
      triggerDownload(blob, fileName);
      void queryClient.invalidateQueries({ queryKey: qk.invoices });
      navigate(`/invoice/${invoice.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSubmitting(false);
    }
  }, [buildBlob, data, navigate, queryClient, saveProfile, saveGenerated]);

  return (
    <div className="space-y-8">
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <h1 className="text-3xl font-extrabold text-gray-900 font-[family-name:var(--font-heading)] tracking-tight">Generate invoice</h1>
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onDownload}
            disabled={!isValid || submitting}
            className="px-4 py-2.5 text-sm font-bold text-gray-700 bg-white border border-orange-200/80 rounded-xl shadow-sm hover:border-[#FF6B35]/60 hover:bg-orange-50/40 transition-all disabled:opacity-50 disabled:cursor-not-allowed font-[family-name:var(--font-heading)]"
          >
            Download PDF
          </button>
          <button
            type="button"
            onClick={onSaveAndDownload}
            disabled={!isValid || submitting}
            className="bg-gradient-to-r from-[#FF6B35] to-[#FF8F65] hover:from-[#F2551C] hover:to-[#FF6B35] text-white px-5 py-2.5 text-sm font-bold rounded-xl shadow-lg shadow-orange-300/35 transition-all disabled:opacity-50 disabled:cursor-not-allowed font-[family-name:var(--font-heading)]"
          >
            {submitting ? 'Saving…' : 'Save & Download'}
          </button>
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 p-3.5 text-sm text-rose-800">
          {error}
        </div>
      )}

      <section className="space-y-3 rounded-2xl bg-white/90 border border-orange-100/80 p-5 shadow-sm">
        <label className="text-xs uppercase font-bold text-[#FF6B35] tracking-wider">Template</label>
        <TemplatePicker value={data.template} onChange={setTemplate} />
      </section>

      <div className="grid lg:grid-cols-2 gap-8 items-start">
        <div className="rounded-2xl bg-white/90 border border-orange-100/80 p-5 sm:p-6 shadow-sm">
          <InvoiceGeneratorForm
            data={data}
            errors={errors}
            onSenderChange={setSender}
            onField={setField}
            onLineItemsChange={setLineItemsCb}
          />
        </div>
        <div className="sticky top-20 h-[760px]">
          <PDFPreview data={previewData} className="w-full h-full border border-orange-100/80 rounded-2xl shadow-sm overflow-hidden bg-white" />
        </div>
      </div>
    </div>
  );
}
