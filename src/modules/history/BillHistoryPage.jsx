import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Search, Eye, Download, Printer, FileSpreadsheet, FileText, Share2, RotateCcw } from 'lucide-react';
import { apiRequest, downloadDocumentPdf, downloadReportExport } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input, Select } from '../../components/ui/Input.jsx';
import { DataTable } from '../../components/ui/DataTable.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

export function BillHistoryPage() {
  const navigate = useNavigate();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);

  const [tab, setTab] = useState('all'); // 'all' | 'invoices' | 'quotations' | 'converted'
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('All');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [minAmount, setMinAmount] = useState('');
  const [maxAmount, setMaxAmount] = useState('');
  const [sortBy, setSortBy] = useState('issueDate');
  const [sortDir, setSortDir] = useState('desc');
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState('');

  const pageSize = 20;

  const { data, isLoading } = useQuery({
    queryKey: [
      'bill-history',
      activeOrgId,
      tab,
      search,
      status,
      fromDate,
      toDate,
      minAmount,
      maxAmount,
      sortBy,
      sortDir,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        type: tab,
        search,
        status,
        from: fromDate,
        to: toDate,
        sortBy,
        sortDir,
        page: String(page),
        pageSize: String(pageSize),
      });
      if (minAmount !== '') params.set('minAmount', minAmount);
      if (maxAmount !== '') params.set('maxAmount', maxAmount);
      return apiRequest(`/history?${params.toString()}`);
    },
    enabled: Boolean(activeOrgId),
  });

  const handleExport = async (fmt) => {
    setExporting(fmt);
    try {
      await downloadReportExport({
        reportType: 'history',
        format: fmt,
        type: tab,
        search,
        status,
        from: fromDate,
        to: toDate,
        minAmount,
        maxAmount,
        sortBy,
        sortDir,
      });
      toast.success(`Exported history (${fmt.toUpperCase()})`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setExporting('');
    }
  };

  const resetFilters = () => {
    setTab('all');
    setSearch('');
    setStatus('All');
    setFromDate('');
    setToDate('');
    setMinAmount('');
    setMaxAmount('');
    setSortBy('issueDate');
    setSortDir('desc');
    setPage(1);
  };

  const summary = data?.summary || {};
  const pagination = data?.pagination || { page: 1, totalPages: 1, total: (data?.items || []).length };

  const columns = [
    {
      accessorKey: 'documentNumber',
      header: 'Document #',
      cell: ({ row }) => (
        <div>
          <button
            type="button"
            onClick={() =>
              navigate(
                row.original.docKind === 'invoice'
                  ? `/invoices/${row.original.id}`
                  : `/quotations/${row.original.id}`
              )
            }
            className="font-mono font-semibold text-[#2563EB] hover:underline cursor-pointer"
          >
            {row.original.documentNumber}
          </button>
          <div className="text-[11px] text-[#64748B] capitalize">
            {row.original.docKind}
            {row.original.convertedInvoiceNumber ? ` · → ${row.original.convertedInvoiceNumber}` : ''}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'customerName',
      header: 'Customer',
      cell: ({ row }) => <span className="font-medium text-[#111827]">{row.original.customerName}</span>,
    },
    {
      accessorKey: 'issueDate',
      header: 'Date',
      cell: ({ row }) => (
        <div className="text-xs font-mono text-[#64748B]">
          <div>{formatDate(row.original.issueDate)}</div>
          {row.original.dueDate && (
            <div className={row.original.isOverdue ? 'text-[#DC2626] font-semibold' : 'text-[11px]'}>
              Due {formatDate(row.original.dueDate)}
            </div>
          )}
        </div>
      ),
    },
    {
      accessorKey: 'amount',
      header: 'Amount',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="text-right tabular-nums">
          <div className="font-semibold text-[#111827]">{formatINR(row.original.amount)}</div>
          {row.original.docKind === 'invoice' && Number(row.original.outstandingBalance) > 0 && (
            <div className={`text-[11px] ${row.original.isOverdue ? 'text-[#DC2626]' : 'text-[#D97706]'}`}>
              Due: {formatINR(row.original.outstandingBalance)}
            </div>
          )}
        </div>
      ),
    },
    {
      accessorKey: 'status',
      header: 'Status',
      cell: ({ row }) => {
        const displayStatus =
          row.original.docKind === 'invoice' && row.original.isOverdue
            ? 'Overdue'
            : row.original.paymentStatus || row.original.status;
        return <StatusLabel status={displayStatus} />;
      },
    },
    {
      accessorKey: 'createdBy',
      header: 'Created By',
      cell: ({ row }) => <span className="text-xs text-[#64748B]">{row.original.createdBy || 'System'}</span>,
    },
    {
      id: 'actions',
      header: '',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="inline-flex items-center gap-1">
          <button
            type="button"
            onClick={() =>
              navigate(
                row.original.docKind === 'invoice'
                  ? `/invoices/${row.original.id}`
                  : `/quotations/${row.original.id}`
              )
            }
            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-slate-100 rounded-md cursor-pointer"
            title="View Document"
          >
            <Eye className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() =>
              downloadDocumentPdf(
                row.original.id,
                row.original.docKind,
                `${row.original.documentNumber}.pdf`
              )
            }
            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
            title="Download PDF"
          >
            <Download className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              navigate(
                row.original.docKind === 'invoice'
                  ? `/invoices/${row.original.id}`
                  : `/quotations/${row.original.id}`
              );
              setTimeout(() => window.print(), 500);
            }}
            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
            title="Print"
          >
            <Printer className="w-4 h-4" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Unified Document History</h2>
          <p className="text-sm text-[#64748B]">
            Search, filter, sort, and export all invoices, quotations, drafts, converted quotations, and cancelled records.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" onClick={() => navigate('/sharing')}>
            <Share2 className="w-3.5 h-3.5" /> Sharing History
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('csv')}>
            <Download className="w-3.5 h-3.5" /> {exporting === 'csv' ? 'Exporting...' : 'CSV'}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('xlsx')}>
            <FileSpreadsheet className="w-3.5 h-3.5" /> {exporting === 'xlsx' ? 'Exporting...' : 'Excel'}
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('pdf')}>
            <FileText className="w-3.5 h-3.5" /> {exporting === 'pdf' ? 'Exporting...' : 'PDF'}
          </Button>
        </div>
      </div>

      {/* Summary Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Matching Documents</div>
          <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
            {summary.totalCount ?? pagination.total ?? 0}
          </div>
          <div className="text-[11px] text-[#64748B]">
            {summary.invoiceCount ?? 0} inv · {summary.quotationCount ?? 0} quo
          </div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Converted Quotations</div>
          <div className="font-display text-lg font-bold text-[#059669] tabular-nums mt-0.5">
            {summary.convertedCount ?? 0}
          </div>
          <div className="text-[11px] text-[#64748B]">Converted to invoice</div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Overdue Invoices</div>
          <div className="font-display text-lg font-bold text-[#DC2626] tabular-nums mt-0.5">
            {summary.overdueCount ?? 0}
          </div>
          <div className="text-[11px] text-[#64748B]">Past due date</div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Filtered Total Value</div>
          <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
            {formatINR(summary.totalAmount || 0)}
          </div>
          <div className="text-[11px] text-[#64748B]">Excludes cancelled</div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Filtered Outstanding</div>
          <div className="font-display text-lg font-bold text-[#D97706] tabular-nums mt-0.5">
            {formatINR(summary.totalOutstanding || 0)}
          </div>
          <div className="text-[11px] text-[#64748B]">Unpaid invoice balance</div>
        </Card>
      </div>

      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-lg">
            {[
              { id: 'all', label: 'All Documents' },
              { id: 'invoices', label: 'Invoices' },
              { id: 'quotations', label: 'Quotations' },
              { id: 'converted', label: 'Converted Quotations' },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setTab(t.id);
                  setPage(1);
                }}
                className={`px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer transition-colors ${
                  tab === t.id ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="w-36"
            >
              <option value="issueDate">Sort: Issue Date</option>
              <option value="amount">Sort: Amount</option>
              <option value="documentNumber">Sort: Doc #</option>
              <option value="createdAt">Sort: Created</option>
            </Select>
            <Select
              value={sortDir}
              onChange={(e) => {
                setSortDir(e.target.value);
                setPage(1);
              }}
              className="w-28"
            >
              <option value="desc">Newest / High</option>
              <option value="asc">Oldest / Low</option>
            </Select>
            <Button variant="ghost" size="sm" onClick={resetFilters}>
              <RotateCcw className="w-3.5 h-3.5" /> Reset
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <Input
              className="pl-9"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search doc # or customer..."
            />
          </div>
          <Select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="w-44"
          >
            <option value="All">All Statuses</option>
            <option value="Paid">Paid</option>
            <option value="Issued">Issued</option>
            <option value="Unpaid">Unpaid</option>
            <option value="Partially Paid">Partially Paid</option>
            <option value="Overdue">Overdue</option>
            <option value="Draft">Draft</option>
            <option value="Sent">Sent</option>
            <option value="Accepted">Accepted</option>
            <option value="Converted to Invoice">Converted to Invoice</option>
            <option value="Rejected">Rejected</option>
            <option value="Expired">Expired</option>
            <option value="Cancelled">Cancelled</option>
          </Select>
          <Input
            type="date"
            value={fromDate}
            onChange={(e) => {
              setFromDate(e.target.value);
              setPage(1);
            }}
            className="w-36"
            title="From Date"
          />
          <Input
            type="date"
            value={toDate}
            onChange={(e) => {
              setToDate(e.target.value);
              setPage(1);
            }}
            className="w-36"
            title="To Date"
          />
          <Input
            type="number"
            min="0"
            step="0.01"
            value={minAmount}
            onChange={(e) => {
              setMinAmount(e.target.value);
              setPage(1);
            }}
            placeholder="Min ₹"
            className="w-28 font-mono"
          />
          <Input
            type="number"
            min="0"
            step="0.01"
            value={maxAmount}
            onChange={(e) => {
              setMaxAmount(e.target.value);
              setPage(1);
            }}
            placeholder="Max ₹"
            className="w-28 font-mono"
          />
        </div>
      </Card>

      <Card>
        <DataTable
          columns={columns}
          data={data?.items || []}
          isLoading={isLoading}
          pageSize={pageSize}
          emptyTitle="No matching documents found"
          emptyDescription="Try clearing filters or broadening your date or amount range."
        />
        {pagination.totalPages > 1 && (
          <div className="px-4 py-3 border-t border-slate-100 flex items-center justify-between text-xs text-[#64748B]">
            <span>
              Page {pagination.page} of {pagination.totalPages} · {pagination.total} total documents
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={pagination.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={pagination.page >= pagination.totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
