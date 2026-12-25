import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Download, FileSpreadsheet, FileText, AlertTriangle, RotateCcw, Share2 } from 'lucide-react';
import { apiRequest, downloadReportExport, fetchReportExport, triggerBlobDownload } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input, Select } from '../../components/ui/Input.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

const REPORT_TABS = [
  { id: 'sales', label: 'Sales Report' },
  { id: 'invoices', label: 'Invoices Report' },
  { id: 'quotations', label: 'Quotations Report' },
  { id: 'gst', label: 'GST Management' },
  { id: 'customers', label: 'Customers Summary' },
  { id: 'payments', label: 'Payments' },
  { id: 'product_sales', label: 'Product Sales' },
];

export function ReportsPage() {
  const navigate = useNavigate();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);

  const [tab, setTab] = useState('sales');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [invStatus, setInvStatus] = useState('All');
  const [quoStatus, setQuoStatus] = useState('All');
  const [salesPeriodTab, setSalesPeriodTab] = useState('monthly'); // 'daily' | 'monthly' | 'yearly'
  const [salesDimTab, setSalesDimTab] = useState('customer'); // 'customer' | 'product' | 'category' | 'rate'
  const [exporting, setExporting] = useState('');

  const { data: salesData, isLoading: loadingSales } = useQuery({
    queryKey: ['reports', 'sales', activeOrgId, fromDate, toDate],
    queryFn: () =>
      apiRequest(`/reports/sales?from=${encodeURIComponent(fromDate)}&to=${encodeURIComponent(toDate)}`),
    enabled: Boolean(activeOrgId && ['sales', 'customers', 'product_sales'].includes(tab)),
  });

  const { data: invReport, isLoading: loadingInv } = useQuery({
    queryKey: ['reports', 'invoices', activeOrgId, fromDate, toDate, invStatus],
    queryFn: () =>
      apiRequest(
        `/reports/invoices?from=${encodeURIComponent(fromDate)}&to=${encodeURIComponent(toDate)}&status=${encodeURIComponent(invStatus)}`
      ),
    enabled: Boolean(activeOrgId && tab === 'invoices'),
  });

  const { data: quoReport, isLoading: loadingQuo } = useQuery({
    queryKey: ['reports', 'quotations', activeOrgId, fromDate, toDate, quoStatus],
    queryFn: () =>
      apiRequest(
        `/reports/quotations?from=${encodeURIComponent(fromDate)}&to=${encodeURIComponent(toDate)}&status=${encodeURIComponent(quoStatus)}`
      ),
    enabled: Boolean(activeOrgId && tab === 'quotations'),
  });

  const { data: gstReport, isLoading: loadingGst } = useQuery({
    queryKey: ['reports', 'gst', activeOrgId, fromDate, toDate],
    queryFn: () =>
      apiRequest(`/reports/gst?from=${encodeURIComponent(fromDate)}&to=${encodeURIComponent(toDate)}`),
    enabled: Boolean(activeOrgId && tab === 'gst'),
  });

  const { data: paymentReport, isLoading: loadingPayments } = useQuery({
    queryKey: ['reports', 'payments', activeOrgId, fromDate, toDate],
    queryFn: () => apiRequest(`/reports/payments?from=${encodeURIComponent(fromDate)}&to=${encodeURIComponent(toDate)}`),
    enabled: Boolean(activeOrgId && tab === 'payments'),
  });

  const handleExport = async (fmt) => {
    setExporting(fmt);
    try {
      const statusParam = tab === 'invoices' ? invStatus : tab === 'quotations' ? quoStatus : 'All';
      await downloadReportExport({
        reportType: tab,
        format: fmt,
        from: fromDate,
        to: toDate,
        status: statusParam,
      });
      toast.success(`Downloaded ${tab} report (${fmt.toUpperCase()})`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setExporting('');
    }
  };

  const handleShare = async () => {
    setExporting('share');
    const reportName = `billcraft-${tab}-report.pdf`;
    try {
      const statusParam = tab === 'invoices' ? invStatus : tab === 'quotations' ? quoStatus : 'All';
      const blob = await fetchReportExport({
        reportType: tab,
        format: 'pdf',
        from: fromDate,
        to: toDate,
        status: statusParam,
      });
      const file = typeof File === 'undefined' ? null : new File([blob], reportName, { type: 'application/pdf' });
      if (file && navigator.share && navigator.canShare?.({ files: [file] })) {
        await navigator.share({
          title: `${REPORT_TABS.find((item) => item.id === tab)?.label || 'Business'} report`,
          text: fromDate || toDate ? `Reporting period: ${fromDate || 'Start'} to ${toDate || 'Today'}` : 'BillCraft business report',
          files: [file],
        });
        toast.success('Report shared');
      } else {
        await triggerBlobDownload(blob, reportName);
        toast.info('File sharing is not available here. The PDF was downloaded so you can attach it to a message.');
      }
    } catch (err) {
      if (err?.name !== 'AbortError') toast.error(err.message || 'Could not share this report');
    } finally {
      setExporting('');
    }
  };

  const salesSummary = salesData?.summary || {};
  const periodRows =
    salesPeriodTab === 'daily'
      ? salesData?.dailySales || []
      : salesPeriodTab === 'yearly'
        ? salesData?.yearlySales || []
        : salesData?.monthlySales || [];

  return (
    <div className="space-y-6 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">
            Business Reports &amp; GST Management
          </h2>
          <p className="text-sm text-[#64748B]">
            Server-computed sales, collections, receivables, quotation conversion, and GST management analytics.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={handleShare}>
            <Share2 className="w-3.5 h-3.5" /> {exporting === 'share' ? 'Preparing…' : 'Share PDF'}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('csv')}>
            <Download className="w-3.5 h-3.5" /> {exporting === 'csv' ? 'Exporting...' : 'Export CSV'}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('xlsx')}>
            <FileSpreadsheet className="w-3.5 h-3.5" /> {exporting === 'xlsx' ? 'Exporting...' : 'Export Excel'}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('pdf')}>
            <FileText className="w-3.5 h-3.5" /> {exporting === 'pdf' ? 'Exporting...' : 'Export PDF'}
          </Button>
        </div>
      </div>

      {/* Report Tabs & Period Filters */}
      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-lg">
          {REPORT_TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer transition-colors ${
                tab === t.id ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {tab === 'invoices' && (
            <Select value={invStatus} onChange={(e) => setInvStatus(e.target.value)} className="w-40">
              <option value="All">All Invoices</option>
              <option value="Draft">Draft</option>
              <option value="Unpaid">Issued (Unpaid)</option>
              <option value="Partially Paid">Partially Paid</option>
              <option value="Paid">Paid</option>
              <option value="Outstanding">Outstanding</option>
              <option value="Overdue">Overdue</option>
              <option value="Cancelled">Cancelled</option>
            </Select>
          )}
          {tab === 'quotations' && (
            <Select value={quoStatus} onChange={(e) => setQuoStatus(e.target.value)} className="w-44">
              <option value="All">All Quotations</option>
              <option value="Draft">Draft</option>
              <option value="Sent">Sent</option>
              <option value="Accepted">Accepted</option>
              <option value="Converted to Invoice">Converted to Invoice</option>
              <option value="Rejected">Rejected</option>
              <option value="Expired">Expired</option>
              <option value="Cancelled">Cancelled</option>
            </Select>
          )}
          <Input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} className="w-36" title="From Date" />
          <Input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} className="w-36" title="To Date" />
          {(fromDate || toDate) && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setFromDate('');
                setToDate('');
              }}
            >
              <RotateCcw className="w-3.5 h-3.5" /> Reset
            </Button>
          )}
        </div>
      </Card>

      {/* SALES REPORT */}
      {tab === 'sales' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <Card className="p-4">
              <div className="text-xs text-[#64748B]">Invoiced Sales (Gross)</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-1">
                {loadingSales ? '—' : formatINR(salesSummary.invoicedGrandTotal || 0)}
              </div>
              <div className="text-[11px] text-[#64748B] mt-0.5">{salesSummary.invoiceCount ?? 0} issued invoices</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-[#64748B]">Taxable Value</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-1">
                {loadingSales ? '—' : formatINR(salesSummary.invoicedTaxable || 0)}
              </div>
              <div className="text-[11px] text-[#64748B] mt-0.5">Tax: {formatINR(salesSummary.invoicedTax || 0)}</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-[#64748B]">Payments Collected</div>
              <div className="font-display text-lg font-bold text-[#16A34A] tabular-nums mt-1">
                {loadingSales ? '—' : formatINR(salesSummary.collectedAmount || 0)}
              </div>
              <div className="text-[11px] text-[#64748B] mt-0.5">{salesSummary.paymentCount ?? 0} posted receipts</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-[#64748B]">Outstanding on Invoices</div>
              <div className="font-display text-lg font-bold text-[#D97706] tabular-nums mt-1">
                {loadingSales ? '—' : formatINR(salesSummary.outstandingOnPeriodInvoices || 0)}
              </div>
              <div className="text-[11px] text-[#64748B] mt-0.5">Unpaid from period bills</div>
            </Card>
            <Card className="p-4">
              <div className="text-xs text-[#64748B]">Total Discounts</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-1">
                {loadingSales ? '—' : formatINR(salesSummary.invoicedDiscount || 0)}
              </div>
              <div className="text-[11px] text-[#64748B] mt-0.5">Line + document discounts</div>
            </Card>
          </div>

          <Card>
            <CardHeader
              title="Sales & Collection Trend"
              subtitle="Invoiced sales (by issueDate) compared against posted payments (by paymentDate)"
              action={
                <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg">
                  {[
                    { id: 'daily', label: 'Daily' },
                    { id: 'monthly', label: 'Monthly' },
                    { id: 'yearly', label: 'Yearly' },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setSalesPeriodTab(p.id)}
                      className={`px-2.5 py-1 text-xs font-medium rounded-md cursor-pointer ${
                        salesPeriodTab === p.id ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              }
            />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                    <th className="h-10 px-4 font-medium">Period</th>
                    <th className="h-10 px-4 font-medium text-right">Invoices</th>
                    <th className="h-10 px-4 font-medium text-right">Taxable Value</th>
                    <th className="h-10 px-4 font-medium text-right">Tax</th>
                    <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                    <th className="h-10 px-4 font-medium text-right">Collected Payments</th>
                    <th className="h-10 px-4 font-medium text-right">Receipts</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {periodRows.map((r, i) => (
                    <tr key={i} className="hover:bg-slate-50">
                      <td className="h-11 px-4 font-mono text-xs font-medium text-[#111827]">
                        {r.date || r.month || r.year}
                      </td>
                      <td className="h-11 px-4 text-right tabular-nums">{r.invoiceCount}</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.taxableTotal)}</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.taxTotal)}</td>
                      <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(r.invoicedTotal)}</td>
                      <td className="h-11 px-4 text-right font-semibold text-[#16A34A] tabular-nums">
                        {formatINR(r.collectedTotal)}
                      </td>
                      <td className="h-11 px-4 text-right tabular-nums text-[#64748B]">{r.paymentCount}</td>
                    </tr>
                  ))}
                  {!periodRows.length && (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-xs text-[#64748B]">
                        No sales or payment records in the selected period.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Sales Breakdown"
              subtitle="Analyze revenue by customer, product/service, category, or GST slab"
              action={
                <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-lg">
                  {[
                    { id: 'customer', label: 'By Customer' },
                    { id: 'product', label: 'By Product/Service' },
                    { id: 'category', label: 'By Category' },
                    { id: 'rate', label: 'By GST Rate' },
                  ].map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setSalesDimTab(d.id)}
                      className={`px-2.5 py-1 text-xs font-medium rounded-md cursor-pointer ${
                        salesDimTab === d.id ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
              }
            />
            <div className="overflow-x-auto">
              {salesDimTab === 'customer' && (
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">Customer</th>
                      <th className="h-10 px-4 font-medium text-right">Invoices</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable</th>
                      <th className="h-10 px-4 font-medium text-right">Tax</th>
                      <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                      <th className="h-10 px-4 font-medium text-right">Paid</th>
                      <th className="h-10 px-4 font-medium text-right">Outstanding</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(salesData?.salesByCustomer || []).map((c) => (
                      <tr key={c.customerId} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-medium text-[#111827]">{c.customerName}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{c.invoiceCount}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxableTotal)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxTotal)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(c.invoicedTotal)}</td>
                        <td className="h-11 px-4 text-right text-[#16A34A] tabular-nums">{formatINR(c.paidOnInvoices)}</td>
                        <td className="h-11 px-4 text-right text-[#D97706] tabular-nums">{formatINR(c.outstandingBalance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {salesDimTab === 'product' && (
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">Product / Service</th>
                      <th className="h-10 px-4 font-medium">Category</th>
                      <th className="h-10 px-4 font-medium">HSN/SAC</th>
                      <th className="h-10 px-4 font-medium text-right">Qty Sold</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable</th>
                      <th className="h-10 px-4 font-medium text-right">Tax</th>
                      <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(salesData?.salesByProduct || []).map((p, idx) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-medium text-[#111827]">{p.productName}</td>
                        <td className="h-11 px-4 text-xs text-[#64748B]">{p.categoryName}</td>
                        <td className="h-11 px-4 font-mono text-xs text-[#64748B]">{p.hsnSac || '—'}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{p.quantitySold}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(p.taxableValue)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(p.taxTotal)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(p.invoicedTotal)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {salesDimTab === 'category' && (
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">Category</th>
                      <th className="h-10 px-4 font-medium text-right">Line Items</th>
                      <th className="h-10 px-4 font-medium text-right">Qty Sold</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable</th>
                      <th className="h-10 px-4 font-medium text-right">Tax</th>
                      <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(salesData?.salesByCategory || []).map((c, idx) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-medium text-[#111827]">{c.categoryName}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{c.lineItemCount}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{c.quantitySold}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxableValue)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxTotal)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(c.invoicedTotal)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {salesDimTab === 'rate' && (
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">GST Rate</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable Value</th>
                      <th className="h-10 px-4 font-medium text-right">CGST</th>
                      <th className="h-10 px-4 font-medium text-right">SGST</th>
                      <th className="h-10 px-4 font-medium text-right">IGST</th>
                      <th className="h-10 px-4 font-medium text-right">Total Tax</th>
                      <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(salesData?.salesByGstRate || []).map((r, idx) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-mono font-medium">{r.gstRate}%</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.taxableValue)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.cgstAmount)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.sgstAmount)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.igstAmount)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.totalTax)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(r.invoicedTotal)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </Card>
        </div>
      )}

      {/* INVOICES REPORT */}
      {tab === 'invoices' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Issued Unpaid</div>
              <div className="font-display text-lg font-bold text-[#2563EB] tabular-nums mt-0.5">
                {loadingInv ? '—' : invReport?.summary?.issuedUnpaidCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{formatINR(invReport?.summary?.issuedUnpaidAmount || 0)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Partially Paid</div>
              <div className="font-display text-lg font-bold text-[#D97706] tabular-nums mt-0.5">
                {loadingInv ? '—' : invReport?.summary?.partiallyPaidCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">Due {formatINR(invReport?.summary?.partiallyPaidOutstanding || 0)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Paid</div>
              <div className="font-display text-lg font-bold text-[#16A34A] tabular-nums mt-0.5">
                {loadingInv ? '—' : invReport?.summary?.paidCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{formatINR(invReport?.summary?.paidAmount || 0)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Outstanding</div>
              <div className="font-display text-lg font-bold text-[#D97706] tabular-nums mt-0.5">
                {loadingInv ? '—' : formatINR(invReport?.summary?.outstandingAmount || 0)}
              </div>
              <div className="text-[11px] text-[#64748B]">{invReport?.summary?.outstandingCount ?? 0} invoice(s)</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Overdue</div>
              <div className="font-display text-lg font-bold text-[#DC2626] tabular-nums mt-0.5">
                {loadingInv ? '—' : formatINR(invReport?.summary?.overdueAmount || 0)}
              </div>
              <div className="text-[11px] text-[#64748B]">{invReport?.summary?.overdueCount ?? 0} past due</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Draft / Cancelled</div>
              <div className="font-display text-lg font-bold text-[#64748B] tabular-nums mt-0.5">
                {invReport?.summary?.draftCount ?? 0} / {invReport?.summary?.cancelledCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">Excluded from revenue</div>
            </Card>
          </div>

          <Card>
            <CardHeader title="Invoice Ledger" subtitle="Click any invoice to inspect snapshot and payment history" />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                    <th className="h-10 px-4 font-medium">Invoice #</th>
                    <th className="h-10 px-4 font-medium">Customer</th>
                    <th className="h-10 px-4 font-medium">Issue Date</th>
                    <th className="h-10 px-4 font-medium">Due Date</th>
                    <th className="h-10 px-4 font-medium">Status</th>
                    <th className="h-10 px-4 font-medium text-right">Total</th>
                    <th className="h-10 px-4 font-medium text-right">Paid</th>
                    <th className="h-10 px-4 font-medium text-right">Outstanding</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(invReport?.items || []).map((inv) => (
                    <tr
                      key={inv.id}
                      onClick={() => navigate(`/invoices/${inv.id}`)}
                      className="hover:bg-slate-50 cursor-pointer"
                    >
                      <td className="h-11 px-4 font-mono text-xs font-semibold text-[#2563EB]">{inv.invoiceNumber}</td>
                      <td className="h-11 px-4 font-medium text-[#111827]">{inv.customerName}</td>
                      <td className="h-11 px-4 font-mono text-xs text-[#64748B]">{formatDate(inv.issueDate)}</td>
                      <td className={`h-11 px-4 font-mono text-xs ${inv.isOverdue ? 'text-[#DC2626] font-semibold' : 'text-[#64748B]'}`}>
                        {formatDate(inv.dueDate)}
                      </td>
                      <td className="h-11 px-4">
                        <StatusLabel status={inv.isOverdue ? 'Overdue' : inv.paymentStatus || inv.status} />
                      </td>
                      <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(inv.grandTotal)}</td>
                      <td className="h-11 px-4 text-right text-[#16A34A] tabular-nums">{formatINR(inv.amountPaid)}</td>
                      <td className="h-11 px-4 text-right font-semibold text-[#D97706] tabular-nums">
                        {formatINR(inv.outstandingBalance)}
                      </td>
                    </tr>
                  ))}
                  {!(invReport?.items || []).length && (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-xs text-[#64748B]">
                        No invoices match the selected filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      {/* QUOTATIONS REPORT */}
      {tab === 'quotations' && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Total Quotations</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {loadingQuo ? '—' : quoReport?.summary?.totalQuotations ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{formatINR(quoReport?.summary?.totalQuotedValue || 0)} quoted</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Sent / Pending</div>
              <div className="font-display text-lg font-bold text-[#2563EB] tabular-nums mt-0.5">
                {quoReport?.summary?.sentCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{quoReport?.summary?.draftCount ?? 0} drafts</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Accepted</div>
              <div className="font-display text-lg font-bold text-[#16A34A] tabular-nums mt-0.5">
                {quoReport?.summary?.acceptedCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">Acceptance: {quoReport?.summary?.acceptanceRate ?? 0}%</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Converted to Invoice</div>
              <div className="font-display text-lg font-bold text-[#059669] tabular-nums mt-0.5">
                {quoReport?.summary?.convertedCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{formatINR(quoReport?.summary?.convertedValue || 0)}</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Conversion Rate</div>
              <div className="font-display text-lg font-bold text-[#2563EB] tabular-nums mt-0.5">
                {quoReport?.summary?.conversionRate ?? 0}%
              </div>
              <div className="text-[11px] text-[#64748B]">Of issued quotations</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Rejected / Expired</div>
              <div className="font-display text-lg font-bold text-[#DC2626] tabular-nums mt-0.5">
                {quoReport?.summary?.rejectedCount ?? 0} / {quoReport?.summary?.expiredCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">{quoReport?.summary?.cancelledCount ?? 0} cancelled</div>
            </Card>
          </div>

          <Card>
            <CardHeader title="Quotation Pipeline" subtitle="Track acceptance and conversion outcomes" />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                    <th className="h-10 px-4 font-medium">Quotation #</th>
                    <th className="h-10 px-4 font-medium">Customer</th>
                    <th className="h-10 px-4 font-medium">Issue Date</th>
                    <th className="h-10 px-4 font-medium">Valid Until</th>
                    <th className="h-10 px-4 font-medium">Status</th>
                    <th className="h-10 px-4 font-medium">Converted Invoice</th>
                    <th className="h-10 px-4 font-medium text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(quoReport?.items || []).map((q) => (
                    <tr
                      key={q.id}
                      onClick={() => navigate(`/quotations/${q.id}`)}
                      className="hover:bg-slate-50 cursor-pointer"
                    >
                      <td className="h-11 px-4 font-mono text-xs font-semibold text-[#2563EB]">{q.quotationNumber}</td>
                      <td className="h-11 px-4 font-medium text-[#111827]">{q.customerName}</td>
                      <td className="h-11 px-4 font-mono text-xs text-[#64748B]">{formatDate(q.issueDate)}</td>
                      <td className="h-11 px-4 font-mono text-xs text-[#64748B]">{formatDate(q.validUntil)}</td>
                      <td className="h-11 px-4"><StatusLabel status={q.status} /></td>
                      <td className="h-11 px-4 font-mono text-xs text-[#059669]">
                        {q.convertedInvoiceNumber || '—'}
                      </td>
                      <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(q.grandTotal)}</td>
                    </tr>
                  ))}
                  {!(quoReport?.items || []).length && (
                    <tr>
                      <td colSpan={7} className="py-8 text-center text-xs text-[#64748B]">
                        No quotations match the selected filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      {/* GST MANAGEMENT REPORT */}
      {tab === 'gst' && (
        <div className="space-y-5">
          <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-3 text-xs text-amber-900">
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Management Report Notice</div>
              <div className="mt-0.5">
                {gstReport?.disclaimer ||
                  'Management GST Summary for internal accounting and reconciliation only. Not a statutory GSTR-1 / GSTR-3B filing or government-certified GST return.'}
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">GST Invoices</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {loadingGst ? '—' : gstReport?.totals?.gstInvoiceCount ?? 0}
              </div>
              <div className="text-[11px] text-[#64748B]">
                +{gstReport?.totals?.nonGstInvoiceCount ?? 0} non-GST
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Taxable Value</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {formatINR(gstReport?.totals?.taxableValue || 0)}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">CGST</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {formatINR(gstReport?.totals?.cgstAmount || 0)}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">SGST</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {formatINR(gstReport?.totals?.sgstAmount || 0)}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">IGST</div>
              <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
                {formatINR(gstReport?.totals?.igstAmount || 0)}
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-xs text-[#64748B]">Total GST Liability</div>
              <div className="font-display text-lg font-bold text-[#2563EB] tabular-nums mt-0.5">
                {formatINR(gstReport?.totals?.totalTax || 0)}
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <Card>
              <CardHeader title="Rate-Wise GST Summary" subtitle="Grouped by GST slab across issued GST invoices" />
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">Rate</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable</th>
                      <th className="h-10 px-4 font-medium text-right">CGST</th>
                      <th className="h-10 px-4 font-medium text-right">SGST</th>
                      <th className="h-10 px-4 font-medium text-right">IGST</th>
                      <th className="h-10 px-4 font-medium text-right">Total Tax</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(gstReport?.rateSummary || []).map((r, i) => (
                      <tr key={i} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-mono font-medium">{r.gstRate}%</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.taxableValue)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.cgstAmount)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.sgstAmount)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(r.igstAmount)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(r.totalTax)}</td>
                      </tr>
                    ))}
                    {!(gstReport?.rateSummary || []).length && (
                      <tr>
                        <td colSpan={6} className="py-6 text-center text-xs text-[#64748B]">No GST tax records in period.</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </Card>

            <Card>
              <CardHeader title="Monthly GST Summary" subtitle="Taxable value & tax totals by month" />
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                      <th className="h-10 px-4 font-medium">Month</th>
                      <th className="h-10 px-4 font-medium text-right">Invoices</th>
                      <th className="h-10 px-4 font-medium text-right">Taxable</th>
                      <th className="h-10 px-4 font-medium text-right">Total Tax</th>
                      <th className="h-10 px-4 font-medium text-right">Grand Total</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(gstReport?.monthlySummary || []).map((m, i) => (
                      <tr key={i} className="hover:bg-slate-50">
                        <td className="h-11 px-4 font-mono text-xs font-medium">{m.month}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{m.invoiceCount}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(m.taxableValue)}</td>
                        <td className="h-11 px-4 text-right tabular-nums">{formatINR(m.totalTax)}</td>
                        <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(m.grandTotal)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader title="HSN / SAC Wise Tax Summary" subtitle="Detailed HSN/SAC taxable and GST breakup" />
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                    <th className="h-10 px-4 font-medium">HSN / SAC</th>
                    <th className="h-10 px-4 font-medium text-right">GST Rate</th>
                    <th className="h-10 px-4 font-medium text-right">Taxable Value</th>
                    <th className="h-10 px-4 font-medium text-right">CGST</th>
                    <th className="h-10 px-4 font-medium text-right">SGST</th>
                    <th className="h-10 px-4 font-medium text-right">IGST</th>
                    <th className="h-10 px-4 font-medium text-right">Total Tax</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(gstReport?.hsnSummary || []).map((row, idx) => (
                    <tr key={idx} className="hover:bg-slate-50">
                      <td className="h-11 px-4 font-mono text-xs">{row.hsnSac}</td>
                      <td className="h-11 px-4 text-right font-mono">{row.gstRate}%</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.taxableValue)}</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.cgstAmount)}</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.sgstAmount)}</td>
                      <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.igstAmount)}</td>
                      <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(row.totalTax)}</td>
                    </tr>
                  ))}
                  {!(gstReport?.hsnSummary || []).length && (
                    <tr>
                      <td colSpan={7} className="py-6 text-center text-xs text-[#64748B]">No HSN/SAC tax lines found.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}

      {/* CUSTOMERS SUMMARY REPORT */}
      {tab === 'customers' && (
        <Card>
          <CardHeader
            title="Customer Financial Summary"
            subtitle="Invoiced, paid, and outstanding balances per customer in the selected date range"
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                  <th className="h-10 px-4 font-medium">Customer</th>
                  <th className="h-10 px-4 font-medium text-right">Issued Invoices</th>
                  <th className="h-10 px-4 font-medium text-right">Taxable Value</th>
                  <th className="h-10 px-4 font-medium text-right">Tax Total</th>
                  <th className="h-10 px-4 font-medium text-right">Invoiced Total</th>
                  <th className="h-10 px-4 font-medium text-right">Paid</th>
                  <th className="h-10 px-4 font-medium text-right">Outstanding</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(salesData?.salesByCustomer || []).map((c) => (
                  <tr key={c.customerId} className="hover:bg-slate-50">
                    <td className="h-11 px-4 font-medium text-[#111827]">{c.customerName}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{c.invoiceCount}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxableTotal)}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{formatINR(c.taxTotal)}</td>
                    <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(c.invoicedTotal)}</td>
                    <td className="h-11 px-4 text-right text-[#16A34A] tabular-nums">{formatINR(c.paidOnInvoices)}</td>
                    <td className="h-11 px-4 text-right font-semibold text-[#D97706] tabular-nums">
                      {formatINR(c.outstandingBalance)}
                    </td>
                  </tr>
                ))}
                {!(salesData?.salesByCustomer || []).length && (
                  <tr>
                    <td colSpan={7} className="py-8 text-center text-xs text-[#64748B]">
                      No customer invoice activity found in the selected period.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {tab === 'product_sales' && (
        <Card>
          <CardHeader
            title="Product & Service Sales"
            subtitle="Quantities and invoice values from the selected reporting period"
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead><tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                <th className="h-10 px-4 font-medium">Product / Service</th>
                <th className="h-10 px-4 font-medium">Category</th>
                <th className="h-10 px-4 font-medium">HSN/SAC</th>
                <th className="h-10 px-4 text-right font-medium">Quantity</th>
                <th className="h-10 px-4 text-right font-medium">Taxable Value</th>
                <th className="h-10 px-4 text-right font-medium">Tax</th>
                <th className="h-10 px-4 text-right font-medium">Invoiced Total</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {(salesData?.salesByProduct || []).map((row, idx) => (
                  <tr key={`${row.productName}-${row.hsnSac}-${idx}`} className="hover:bg-slate-50">
                    <td className="h-11 px-4 font-medium text-[#111827]">{row.productName}</td>
                    <td className="h-11 px-4">{row.categoryName || '—'}</td>
                    <td className="h-11 px-4 font-mono text-xs">{row.hsnSac || '—'}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{row.quantitySold}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.taxableValue)}</td>
                    <td className="h-11 px-4 text-right tabular-nums">{formatINR(row.taxTotal)}</td>
                    <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(row.invoicedTotal)}</td>
                  </tr>
                ))}
                {!(salesData?.salesByProduct || []).length && (
                  <tr><td colSpan={7} className="py-8 text-center text-xs text-[#64748B]">
                    No product or service sales found in the selected period.
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {tab === 'payments' && (
        <Card>
          <CardHeader
            title="Payment & Collections"
            subtitle={`${paymentReport?.summary?.paymentCount ?? 0} posted payment(s) · ${formatINR(paymentReport?.summary?.totalCollected || 0)} collected`}
          />
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead><tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                <th className="h-10 px-4 font-medium">Date</th><th className="h-10 px-4 font-medium">Invoice</th>
                <th className="h-10 px-4 font-medium">Customer</th><th className="h-10 px-4 font-medium">Method</th>
                <th className="h-10 px-4 font-medium">Reference</th><th className="h-10 px-4 text-right font-medium">Amount</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {(paymentReport?.items || []).map((row) => (
                  <tr key={row.id || `${row.invoiceNumber}-${row.paymentDate}-${row.referenceNumber}`} className="hover:bg-slate-50">
                    <td className="h-11 px-4">{formatDate(row.paymentDate)}</td><td className="h-11 px-4 font-mono text-xs">{row.invoiceNumber}</td>
                    <td className="h-11 px-4">{row.customerName}</td><td className="h-11 px-4">{row.paymentMethod}</td>
                    <td className="h-11 px-4">{row.referenceNumber || '—'}</td>
                    <td className="h-11 px-4 text-right font-semibold tabular-nums">{formatINR(row.amount)}</td>
                  </tr>
                ))}
                {!(paymentReport?.items || []).length && (
                  <tr><td colSpan={6} className="py-8 text-center text-xs text-[#64748B]">
                    {loadingPayments ? 'Loading payments…' : 'No posted payments found in the selected period.'}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
