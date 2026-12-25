import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import {
  Plus,
  FileText,
  FileSpreadsheet,
  Layers,
  UserPlus,
  PackagePlus,
  ArrowUpRight,
  Calendar,
} from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input } from '../../components/ui/Input.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

const PIE_COLORS = ['#16A34A', '#2563EB', '#D97706', '#DC2626', '#64748B'];

export function DashboardPage() {
  const navigate = useNavigate();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);

  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard', activeOrgId, fromDate, toDate],
    queryFn: () => {
      const params = new URLSearchParams();
      if (fromDate) params.set('from', fromDate);
      if (toDate) params.set('to', toDate);
      const qs = params.toString();
      return apiRequest(`/reports/dashboard${qs ? `?${qs}` : ''}`);
    },
    enabled: Boolean(activeOrgId),
  });

  const applyPreset = (preset) => {
    const now = new Date();
    const today = now.toISOString().slice(0, 10);
    if (preset === 'all') {
      setFromDate('');
      setToDate('');
      return;
    }
    if (preset === 'month') {
      setFromDate(`${today.slice(0, 7)}-01`);
      setToDate(today);
      return;
    }
    if (preset === '30d') {
      const past = new Date(now.getTime() - 29 * 86400000).toISOString().slice(0, 10);
      setFromDate(past);
      setToDate(today);
      return;
    }
    if (preset === 'fy') {
      const year = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
      setFromDate(`${year}-04-01`);
      setToDate(today);
    }
  };

  const stats = data?.stats || {};
  const monthlyTrends = data?.monthlyTrends || [];
  const paymentOverview = data?.paymentStatusOverview || [];
  const topCustomers = data?.topCustomers || [];
  const topProducts = data?.topProducts || [];

  const kpis = [
    {
      label: 'Total Invoiced',
      value: formatINR(stats.totalInvoicedAmount ?? stats.totalRevenue ?? 0),
      sub: `${stats.issuedInvoices ?? 0} issued · ${stats.totalInvoices ?? 0} total`,
    },
    {
      label: 'Total Collected',
      value: formatINR(stats.totalCollectedAmount ?? 0),
      sub: 'Posted ledger receipts',
      accent: 'text-[#16A34A]',
    },
    {
      label: 'Outstanding Balance',
      value: formatINR(stats.outstandingBalance ?? stats.pendingPayments ?? 0),
      sub: 'Unpaid invoice receivables',
      accent: 'text-[#D97706]',
    },
    {
      label: 'Overdue Balance',
      value: formatINR(stats.overdueBalance ?? 0),
      sub: `${stats.overdueInvoiceCount ?? 0} overdue invoice(s)`,
      accent: Number(stats.overdueBalance || 0) > 0 ? 'text-[#DC2626]' : 'text-[#111827]',
    },
    {
      label: 'Quotation Conversion',
      value: `${stats.quotationConversionRate ?? 0}%`,
      sub: `${stats.convertedQuotations ?? 0} converted of ${stats.totalQuotations ?? 0}`,
      accent: 'text-[#2563EB]',
    },
    {
      label: 'Master Catalog',
      value: `${stats.totalCustomers ?? 0} / ${stats.totalProducts ?? 0}`,
      sub: `${stats.totalCustomers ?? 0} customers · ${stats.totalTemplates ?? 0} templates`,
    },
  ];

  return (
    <div className="space-y-6 max-w-[1400px] mx-auto">
      {/* Quick Actions Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Business Overview</h2>
          <p className="text-sm text-[#64748B]">
            Track invoiced revenue, collected payments, receivables, and quotation conversion performance.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => navigate('/invoices/new')}>
            <Plus className="w-4 h-4" />
            Create Invoice
          </Button>
          <Button variant="secondary" onClick={() => navigate('/quotations/new')}>
            <FileSpreadsheet className="w-4 h-4" />
            Create Quotation
          </Button>
          <Button variant="secondary" onClick={() => navigate('/templates')}>
            <Layers className="w-4 h-4" />
            Design Template
          </Button>
          <Button variant="secondary" onClick={() => navigate('/customers?action=new')}>
            <UserPlus className="w-4 h-4" />
            Add Customer
          </Button>
          <Button variant="secondary" onClick={() => navigate('/products?action=new')}>
            <PackagePlus className="w-4 h-4" />
            Add Product
          </Button>
        </div>
      </div>

      {/* Period Filter Bar */}
      <Card className="p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Calendar className="w-4 h-4 text-[#64748B]" />
          <span className="font-medium text-[#475569]">Reporting Period:</span>
          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg">
            {[
              { id: 'all', label: 'All Time' },
              { id: 'month', label: 'This Month' },
              { id: '30d', label: 'Last 30 Days' },
              { id: 'fy', label: 'This FY' },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p.id)}
                className="px-2.5 py-1 text-xs font-medium rounded-md text-[#475569] hover:bg-white hover:text-[#111827] cursor-pointer transition-colors"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="w-36 h-8 text-xs"
            title="From Date"
          />
          <span className="text-xs text-[#64748B]">to</span>
          <Input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="w-36 h-8 text-xs"
            title="To Date"
          />
          {(fromDate || toDate) && (
            <Button variant="ghost" size="sm" onClick={() => applyPreset('all')}>
              Clear
            </Button>
          )}
        </div>
      </Card>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        {kpis.map((kpi) => (
          <Card key={kpi.label} className="p-4">
            <div className="text-xs font-medium text-[#64748B]">{kpi.label}</div>
            <div className={`font-display text-xl font-bold mt-1.5 tabular-nums ${kpi.accent || 'text-[#111827]'}`}>
              {isLoading ? '—' : kpi.value}
            </div>
            <div className="text-[11px] text-[#64748B] mt-1 truncate">{kpi.sub}</div>
          </Card>
        ))}
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <Card className="lg:col-span-5">
          <CardHeader title="Monthly Invoiced vs Collected (INR)" subtitle="Issued sales vs posted payment collections" />
          <div className="p-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={monthlyTrends}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                <YAxis
                  tick={{ fontSize: 11, fill: '#64748B' }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v) => `₹${Math.round(v / 1000)}k`}
                />
                <Tooltip formatter={(val) => formatINR(val)} />
                <Area type="monotone" dataKey="revenue" name="Invoiced" stroke="#2563EB" fill="#2563EB" fillOpacity={0.12} strokeWidth={2} />
                <Area type="monotone" dataKey="collected" name="Collected" stroke="#16A34A" fill="#16A34A" fillOpacity={0.08} strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="lg:col-span-4">
          <CardHeader title="Invoice Generation Trends" subtitle="Monthly issued documents" />
          <div className="p-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={monthlyTrends}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748B' }} axisLine={false} tickLine={false} />
                <Tooltip />
                <Bar dataKey="invoices" name="Invoices" fill="#2563EB" radius={[4, 4, 0, 0]} barSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="lg:col-span-3">
          <CardHeader title="Invoice Status Mix" subtitle="Includes dynamic overdue" />
          <div className="p-4 h-64 flex flex-col justify-between">
            <div className="h-44">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={paymentOverview}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={42}
                    outerRadius={68}
                    paddingAngle={2}
                  >
                    {paymentOverview.map((_, index) => (
                      <Cell key={index} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="flex flex-wrap gap-x-3 gap-y-1 justify-center text-xs text-[#64748B]">
              {paymentOverview.map((entry, idx) => (
                <span key={entry.name} className="inline-flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full" style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }} />
                  <span>{entry.name}: {entry.value}</span>
                </span>
              ))}
            </div>
          </div>
        </Card>
      </div>

      {/* Top Performers Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card>
          <CardHeader
            title="Top Customers"
            subtitle="Ranked by invoiced value in period"
            action={
              <button
                type="button"
                onClick={() => navigate('/reports')}
                className="text-xs font-medium text-[#2563EB] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                Full reports <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            }
          />
          <div className="divide-y divide-slate-100">
            {topCustomers.map((c) => (
              <div key={c.id} className="px-5 py-3 flex items-center justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <div className="font-medium text-[#111827] truncate">{c.customerName}</div>
                  <div className="text-xs text-[#64748B]">
                    {c.invoiceCount} invoice(s) · Paid {formatINR(c.totalPaid)}
                  </div>
                </div>
                <div className="text-right tabular-nums shrink-0">
                  <div className="font-semibold text-[#111827]">{formatINR(c.totalBilled)}</div>
                  {Number(c.outstandingBalance) > 0 && (
                    <div className="text-[11px] text-[#D97706]">Due: {formatINR(c.outstandingBalance)}</div>
                  )}
                </div>
              </div>
            ))}
            {!topCustomers.length && (
              <div className="px-5 py-6 text-xs text-[#64748B]">No invoiced customer activity in this period.</div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Top Products & Services"
            subtitle="Ranked by invoiced revenue in period"
            action={
              <button
                type="button"
                onClick={() => navigate('/reports')}
                className="text-xs font-medium text-[#2563EB] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                Sales breakdown <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            }
          />
          <div className="divide-y divide-slate-100">
            {topProducts.map((p, idx) => (
              <div key={idx} className="px-5 py-3 flex items-center justify-between gap-3 text-sm">
                <div className="min-w-0">
                  <div className="font-medium text-[#111827] truncate">{p.productName}</div>
                  <div className="text-xs text-[#64748B]">
                    {p.hsnSac ? `HSN ${p.hsnSac} · ` : ''}Qty sold: {p.totalQuantity}
                  </div>
                </div>
                <div className="font-semibold text-[#111827] tabular-nums shrink-0">{formatINR(p.totalRevenue)}</div>
              </div>
            ))}
            {!topProducts.length && (
              <div className="px-5 py-6 text-xs text-[#64748B]">No invoiced line items in this period.</div>
            )}
          </div>
        </Card>
      </div>

      {/* Bottom Grid: Recent Invoices, Quotations, Activities */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <Card>
          <CardHeader
            title="Recent Invoices"
            action={
              <button
                type="button"
                onClick={() => navigate('/invoices')}
                className="text-xs font-medium text-[#2563EB] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                View all <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            }
          />
          <div className="divide-y divide-slate-100">
            {(data?.recentInvoices || []).map((inv) => {
              const dispStatus = inv.isOverdue ? 'Overdue' : inv.paymentStatus || inv.status;
              return (
                <button
                  key={inv.id}
                  type="button"
                  onClick={() => navigate(`/invoices/${inv.id}`)}
                  className="w-full px-5 py-3 flex items-center justify-between gap-3 hover:bg-slate-50 text-left transition-colors cursor-pointer"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <FileText className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      <span className="text-sm font-medium text-[#111827] font-mono">{inv.invoiceNumber}</span>
                    </div>
                    <div className="text-xs text-[#64748B] mt-0.5 truncate">
                      {inv.customerName} · {formatDate(inv.issueDate)}
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-sm font-semibold text-[#111827] tabular-nums">{formatINR(inv.grandTotal)}</div>
                    <StatusLabel status={dispStatus} className="mt-0.5 justify-end" />
                  </div>
                </button>
              );
            })}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Recent Quotations"
            action={
              <button
                type="button"
                onClick={() => navigate('/quotations')}
                className="text-xs font-medium text-[#2563EB] hover:underline inline-flex items-center gap-1 cursor-pointer"
              >
                View all <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
            }
          />
          <div className="divide-y divide-slate-100">
            {(data?.recentQuotations || []).map((quo) => (
              <button
                key={quo.id}
                type="button"
                onClick={() => navigate(`/quotations/${quo.id}`)}
                className="w-full px-5 py-3 flex items-center justify-between gap-3 hover:bg-slate-50 text-left transition-colors cursor-pointer"
              >
                <div className="min-w-0">
                  <div className="text-sm font-medium text-[#111827] font-mono">{quo.quotationNumber}</div>
                  <div className="text-xs text-[#64748B] mt-0.5 truncate">
                    {quo.customerName} · {formatDate(quo.issueDate)}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className="text-sm font-semibold text-[#111827] tabular-nums">{formatINR(quo.grandTotal)}</div>
                  <StatusLabel status={quo.status} className="mt-0.5 justify-end" />
                </div>
              </button>
            ))}
          </div>
        </Card>

        {/* <Card>
          <CardHeader title="Recent Activities" subtitle="Organization audit trail" />
          <div className="divide-y divide-slate-100">
            {(data?.recentActivities || []).map((act) => (
              <div key={act.id} className="px-5 py-3">
                <div className="text-sm text-[#111827]">{act.metadata?.summary || act.action}</div>
                <div className="text-xs text-[#64748B] mt-0.5">
                  {act.userName || 'System'} · {formatDate(act.createdAt, 'dd MMM yyyy, HH:mm')}
                </div>
              </div>
            ))}
          </div>
        </Card> */}
      </div>
    </div>
  );
}
