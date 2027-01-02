import { DollarSign, Clock, CheckCircle2 } from 'lucide-react'
import type { Invoice } from '../types'
import { formatMoney } from './format'

export default function StatsCards({ invoices }: { invoices: Invoice[] }) {
  const open = invoices.filter((inv) => inv.status !== 'paid')
  const outstanding = open.reduce((sum, inv) => sum + (inv.balance_due ?? inv.invoice_amount), 0)
  const paidCount = invoices.length - open.length

  const figures = [
    {
      label: 'Outstanding',
      value: formatMoney(outstanding),
      icon: DollarSign,
      bar: 'from-[#FF6B35] to-[#FF8F65]',
      iconBg: 'bg-orange-50 text-[#FF6B35] border-orange-100',
      border: 'border-orange-100/90',
    },
    {
      label: 'Being chased',
      value: String(open.length),
      icon: Clock,
      bar: 'from-violet-500 to-purple-500',
      iconBg: 'bg-violet-50 text-violet-600 border-violet-100',
      border: 'border-violet-100/90',
    },
    {
      label: 'Settled',
      value: `${paidCount} of ${invoices.length}`,
      icon: CheckCircle2,
      bar: 'from-teal-500 to-emerald-500',
      iconBg: 'bg-emerald-50 text-emerald-600 border-emerald-100',
      border: 'border-emerald-100/90',
    },
  ]

  return (
    <dl className="grid grid-cols-1 sm:grid-cols-3 gap-5 stagger">
      {figures.map((f) => {
        const Icon = f.icon
        return (
          <div
            key={f.label}
            className={`relative overflow-hidden rounded-2xl bg-white border ${f.border} p-6 shadow-sm card-lift animate-fade-up`}
          >
            <div className={`absolute top-0 inset-x-0 h-1 bg-gradient-to-r ${f.bar}`} />
            <div className="flex items-center justify-between gap-3">
              <dt className="text-sm font-semibold text-gray-500">{f.label}</dt>
              <span className={`w-9 h-9 rounded-xl border flex items-center justify-center ${f.iconBg}`}>
                <Icon className="w-4 h-4" />
              </span>
            </div>
            <dd className="mt-3 text-3xl font-extrabold text-gray-900 font-[family-name:var(--font-heading)] tracking-[-0.02em] tabular-nums">
              {f.value}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}
