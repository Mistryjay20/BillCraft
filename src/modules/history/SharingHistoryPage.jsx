import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Search, Download, FileSpreadsheet, FileText, Link2, MessageCircle, ExternalLink } from 'lucide-react';
import { apiRequest, downloadReportExport } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatDate } from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input, Select } from '../../components/ui/Input.jsx';
import { DataTable } from '../../components/ui/DataTable.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

export function SharingHistoryPage() {
  const navigate = useNavigate();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);

  const [docKind, setDocKind] = useState('all');
  const [method, setMethod] = useState('all');
  const [status, setStatus] = useState('all');
  const [search, setSearch] = useState('');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState('');
  const pageSize = 20;

  const { data, isLoading } = useQuery({
    queryKey: ['sharing-history', activeOrgId, docKind, method, status, search, fromDate, toDate, page],
    queryFn: () => {
      const params = new URLSearchParams({
        docKind,
        method,
        status,
        search,
        from: fromDate,
        to: toDate,
        page: String(page),
        pageSize: String(pageSize),
      });
      return apiRequest(`/sharing-history?${params.toString()}`);
    },
    enabled: Boolean(activeOrgId),
  });

  const handleExport = async (fmt) => {
    setExporting(fmt);
    try {
      await downloadReportExport({
        reportType: 'sharing',
        format: fmt,
        docKind,
        method,
        status: status === 'all' ? 'All' : status,
        search,
        from: fromDate,
        to: toDate,
      });
      toast.success(`Exported sharing history (${fmt.toUpperCase()})`);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setExporting('');
    }
  };

  const summary = data?.summary || {};
  const pagination = data?.pagination || { page: 1, totalPages: 1, total: 0 };

  const columns = [
    {
      accessorKey: 'documentNumber',
      header: 'Document',
      cell: ({ row }) => (
        <div>
          <button
            type="button"
            onClick={() =>
              navigate(
                row.original.docKind === 'invoice'
                  ? `/invoices/${row.original.documentId}`
                  : `/quotations/${row.original.documentId}`
              )
            }
            className="font-mono font-semibold text-[#2563EB] hover:underline inline-flex items-center gap-1 cursor-pointer"
          >
            {row.original.documentNumber}
            <ExternalLink className="w-3 h-3" />
          </button>
          <div className="text-[11px] text-[#64748B] capitalize">{row.original.docKind}</div>
        </div>
      ),
    },
    {
      accessorKey: 'customerName',
      header: 'Customer',
      cell: ({ row }) => <span className="font-medium text-[#111827]">{row.original.customerName}</span>,
    },
    {
      accessorKey: 'method',
      header: 'Method & Target',
      cell: ({ row }) => (
        <div className="text-xs">
          <div className="inline-flex items-center gap-1.5 font-medium text-[#111827]">
            {row.original.source === 'share_link' ? (
              <Link2 className="w-3.5 h-3.5 text-[#2563EB]" />
            ) : (
              <MessageCircle className="w-3.5 h-3.5 text-[#16A34A]" />
            )}
            {row.original.method}
          </div>
          <div className="text-[11px] font-mono text-[#64748B] mt-0.5">
            {row.original.tokenPreview
              ? `Token: ${row.original.tokenPreview}`
              : row.original.recipientPhone || '—'}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'linkStatus',
      header: 'Link / Delivery Status',
      cell: ({ row }) => (
        <div>
          <StatusLabel status={row.original.linkStatus} />
          {row.original.expiresAt && (
            <div className="text-[11px] text-[#64748B] font-mono mt-0.5">
              Exp: {formatDate(row.original.expiresAt)}
            </div>
          )}
        </div>
      ),
    },
    {
      accessorKey: 'accessCount',
      header: 'Access Tracking',
      cell: ({ row }) =>
        row.original.source === 'share_link' ? (
          <div className="text-xs">
            <div className="font-semibold tabular-nums text-[#111827]">
              {row.original.accessCount} view{row.original.accessCount === 1 ? '' : 's'}
            </div>
            <div className="text-[11px] text-[#64748B]">
              {row.original.lastAccessedAt
                ? `Last: ${formatDate(row.original.lastAccessedAt, 'dd MMM, HH:mm')}`
                : 'Not viewed yet'}
            </div>
          </div>
        ) : (
          <span className="text-xs text-[#64748B]">WhatsApp redirect logged</span>
        ),
    },
    {
      accessorKey: 'sharedAt',
      header: 'Shared By',
      cell: ({ row }) => (
        <div className="text-xs">
          <div className="text-[#111827]">{row.original.sharedByName}</div>
          <div className="text-[11px] text-[#64748B] font-mono">
            {formatDate(row.original.sharedAt, 'dd MMM yyyy, HH:mm')}
          </div>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Sharing History</h2>
          <p className="text-sm text-[#64748B]">
            Unified audit trail of quotation public share links, expiry/revocation status, views, and WhatsApp shares.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('csv')}>
            <Download className="w-3.5 h-3.5" /> CSV
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('xlsx')}>
            <FileSpreadsheet className="w-3.5 h-3.5" /> Excel
          </Button>
          <Button variant="secondary" size="sm" disabled={Boolean(exporting)} onClick={() => handleExport('pdf')}>
            <FileText className="w-3.5 h-3.5" /> PDF
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Total Share Events</div>
          <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
            {summary.totalShares ?? 0}
          </div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Public Links</div>
          <div className="font-display text-lg font-bold text-[#2563EB] tabular-nums mt-0.5">
            {summary.publicLinkCount ?? 0}
          </div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">WhatsApp Shares</div>
          <div className="font-display text-lg font-bold text-[#16A34A] tabular-nums mt-0.5">
            {summary.whatsappCount ?? 0}
          </div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Active Links</div>
          <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
            {summary.activeLinkCount ?? 0}
          </div>
          <div className="text-[11px] text-[#64748B]">
            {summary.revokedLinkCount ?? 0} revoked · {summary.expiredLinkCount ?? 0} expired
          </div>
        </Card>
        <Card className="p-3.5">
          <div className="text-xs text-[#64748B]">Total Public Views</div>
          <div className="font-display text-lg font-bold text-[#111827] tabular-nums mt-0.5">
            {summary.totalAccessCount ?? 0}
          </div>
        </Card>
      </div>

      <Card className="p-4 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search doc #, customer, phone, or token preview..."
          />
        </div>
        <Select
          value={method}
          onChange={(e) => {
            setMethod(e.target.value);
            setPage(1);
          }}
          className="w-40"
        >
          <option value="all">All Channels</option>
          <option value="public_link">Public Link</option>
          <option value="whatsapp">WhatsApp</option>
        </Select>
        <Select
          value={docKind}
          onChange={(e) => {
            setDocKind(e.target.value);
            setPage(1);
          }}
          className="w-36"
        >
          <option value="all">All Docs</option>
          <option value="invoice">Invoices</option>
          <option value="quotation">Quotations</option>
        </Select>
        <Select
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            setPage(1);
          }}
          className="w-36"
        >
          <option value="all">All Statuses</option>
          <option value="active">Active</option>
          <option value="expired">Expired</option>
          <option value="revoked">Revoked</option>
          <option value="logged">Logged</option>
        </Select>
        <Input
          type="date"
          value={fromDate}
          onChange={(e) => {
            setFromDate(e.target.value);
            setPage(1);
          }}
          className="w-36"
        />
        <Input
          type="date"
          value={toDate}
          onChange={(e) => {
            setToDate(e.target.value);
            setPage(1);
          }}
          className="w-36"
        />
      </Card>

      <Card>
        <DataTable
          columns={columns}
          data={data?.items || []}
          isLoading={isLoading}
          pageSize={pageSize}
          emptyTitle="No sharing history recorded"
          emptyDescription="Share an invoice or quotation via WhatsApp or generate a public quotation link to see activity here."
        />
        {pagination.totalPages > 1 && (
          <div className="px-4 py-3 border-t border-slate-100 flex items-center justify-between text-xs text-[#64748B]">
            <span>
              Page {pagination.page} of {pagination.totalPages} · {pagination.total} entries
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
