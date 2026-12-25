import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  Plus,
  Search,
  Eye,
  Download,
  Copy,
  ArrowRightLeft,
  Pencil,
  Trash2,
  ExternalLink,
  Send,
  Clock,
  AlertTriangle,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  RotateCcw,
} from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input, Select } from '../../components/ui/Input.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

const QUO_TABS = ['All', 'Draft', 'Sent', 'Accepted', 'Converted to Invoice', 'Rejected', 'Expired', 'Cancelled'];

const EXPIRY_FILTERS = [
  { value: '', label: 'All Validity & Follow-ups' },
  { value: 'expiring_soon', label: 'Expiring Soon (7d)' },
  { value: 'overdue', label: 'Overdue (Sent & Past Valid Until)' },
  { value: 'expired', label: 'Expired / Overdue' },
  { value: 'pending_followup', label: 'Pending Follow-up' },
  { value: 'changes_requested', label: 'Changes Requested' },
];

const SORT_OPTIONS = [
  { value: 'created_at:desc', label: 'Newest Created' },
  { value: 'issue_date:desc', label: 'Issue Date (Newest)' },
  { value: 'valid_until:asc', label: 'Valid Until (Earliest)' },
  { value: 'grand_total:desc', label: 'Amount (High to Low)' },
  { value: 'grand_total:asc', label: 'Amount (Low to High)' },
  { value: 'quotation_number:desc', label: 'Quotation # (Desc)' },
];

export function QuotationsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);

  const [status, setStatus] = useState('All');
  const [search, setSearch] = useState('');
  const [customerId, setCustomerId] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [expiryFilter, setExpiryFilter] = useState('');
  const [sortOption, setSortOption] = useState('created_at:desc');
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const [draftToDelete, setDraftToDelete] = useState(null);

  const [sortBy, sortDir] = sortOption.split(':');

  const { data: custData } = useQuery({
    queryKey: ['customers-filter-list', activeOrgId],
    queryFn: () => apiRequest('/customers'),
    enabled: Boolean(activeOrgId),
  });

  const { data: analytics } = useQuery({
    queryKey: ['quotation-analytics', activeOrgId],
    queryFn: () => apiRequest('/quotations/analytics'),
    enabled: Boolean(activeOrgId),
  });

  const { data, isLoading } = useQuery({
    queryKey: ['quotations', activeOrgId, status, search, customerId, dateFrom, dateTo, expiryFilter, sortOption, page],
    queryFn: () => {
      const params = new URLSearchParams({
        status,
        search,
        customerId,
        dateFrom,
        dateTo,
        expiryFilter,
        sortBy,
        sortDir,
        page: String(page),
        pageSize: String(pageSize),
      });
      return apiRequest(`/quotations?${params.toString()}`);
    },
    enabled: Boolean(activeOrgId),
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['quotations'] });
    queryClient.invalidateQueries({ queryKey: ['quotation-analytics'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard'] });
  };

  const sendMutation = useMutation({
    mutationFn: (id) => apiRequest(`/quotations/${id}/transition`, { method: 'POST', body: { status: 'Sent' } }),
    onSuccess: (res) => {
      invalidateAll();
      toast.success(`Quotation ${res.quotationNumber} marked Sent`);
    },
    onError: (err) => toast.error(err.message),
  });

  const convertMutation = useMutation({
    mutationFn: (id) => apiRequest(`/quotations/${id}/convert`, { method: 'POST' }),
    onSuccess: (res) => {
      invalidateAll();
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      toast.success(`Converted to Invoice ${res.invoiceNumber}`);
      navigate(`/invoices/${res.invoiceId}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteDraftMutation = useMutation({
    mutationFn: (id) => apiRequest(`/quotations/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      invalidateAll();
      setDraftToDelete(null);
      toast.success(`Deleted draft ${res.quotationNumber || ''}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const processExpiredMutation = useMutation({
    mutationFn: () => apiRequest('/quotations/process-expired', { method: 'POST' }),
    onSuccess: (res) => {
      invalidateAll();
      if (res.processedCount > 0) {
        toast.success(`Marked ${res.processedCount} overdue quotation(s) as Expired`);
      } else {
        toast.info('No overdue Sent quotations needed expiry update');
      }
    },
    onError: (err) => toast.error(err.message),
  });

  const resetFilters = () => {
    setStatus('All');
    setSearch('');
    setCustomerId('');
    setDateFrom('');
    setDateTo('');
    setExpiryFilter('');
    setSortOption('created_at:desc');
    setPage(1);
  };

  const hasActiveFilters = Boolean(
    status !== 'All' || search || customerId || dateFrom || dateTo || expiryFilter || sortOption !== 'created_at:desc'
  );

  const items = data?.items || [];
  const total = data?.total ?? items.length;
  const totalPages = data?.totalPages || 1;
  const customers = custData?.items || [];

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Quotations</h2>
          <p className="text-sm text-[#64748B]">
            Track commercial proposals, customer responses, follow-ups, expiry, and invoice conversions.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canEdit && Number(analytics?.overdueCount || 0) > 0 && (
            <Button
              variant="secondary"
              onClick={() => processExpiredMutation.mutate()}
              disabled={processExpiredMutation.isPending}
            >
              <Clock className="w-4 h-4 text-[#D97706]" />
              {processExpiredMutation.isPending
                ? 'Updating Expired...'
                : `Mark ${analytics.overdueCount} Overdue Expired`}
            </Button>
          )}
          {canEdit && (
            <Button onClick={() => navigate('/quotations/new')}>
              <Plus className="w-4 h-4" />
              Create Quotation
            </Button>
          )}
        </div>
      </div>

      {/* Analytics KPI Strip */}
      {analytics && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Card className="p-4">
            <div className="text-xs font-medium text-[#64748B]">Total Quotations</div>
            <div className="mt-1 flex items-baseline justify-between gap-2">
              <span className="font-display text-2xl font-bold text-[#111827] tabular-nums">
                {analytics.totalQuotations}
              </span>
              <span className="text-xs font-mono text-[#475569] tabular-nums">
                Quoted: {formatINR(analytics.quotedValue)}
              </span>
            </div>
            <div className="mt-1.5 text-[11px] text-[#64748B] flex flex-wrap gap-2">
              <span>Draft: {analytics.draftCount}</span>
              <span>·</span>
              <span>Sent: {analytics.sentCount}</span>
              <span>·</span>
              <span>Expired: {analytics.expiredCount}</span>
            </div>
          </Card>

          <Card className="p-4">
            <div className="text-xs font-medium text-[#64748B]">Acceptance Rate</div>
            <div className="mt-1 flex items-baseline justify-between gap-2">
              <span className="font-display text-2xl font-bold text-[#16A34A] tabular-nums">
                {analytics.acceptanceRate}%
              </span>
              <span className="text-xs text-[#475569] tabular-nums">
                {analytics.acceptedCount} / {analytics.issuedDenominator} issued
              </span>
            </div>
            <div className="mt-1.5 text-[11px] text-[#64748B]">
              Awaiting conversion: {analytics.acceptedPendingCount} · Rejected: {analytics.rejectedCount}
            </div>
          </Card>

          <Card className="p-4">
            <div className="text-xs font-medium text-[#64748B]">Conversion &amp; Won Value</div>
            <div className="mt-1 flex items-baseline justify-between gap-2">
              <span className="font-display text-2xl font-bold text-[#2563EB] tabular-nums">
                {analytics.conversionRate}%
              </span>
              <span className="text-xs font-mono font-semibold text-[#111827] tabular-nums">
                {formatINR(analytics.convertedValue)}
              </span>
            </div>
            <div className="mt-1.5 text-[11px] text-[#64748B]">
              {analytics.convertedCount} converted to invoices ({analytics.acceptedToConvertedRate}% of accepted)
            </div>
          </Card>

          <Card className="p-4">
            <div className="text-xs font-medium text-[#64748B]">Expiry &amp; Follow-up Queue</div>
            <div className="mt-1 flex items-baseline justify-between gap-2">
              <span className="font-display text-2xl font-bold text-[#D97706] tabular-nums">
                {analytics.pendingFollowUpsCount}
              </span>
              <span className="text-xs text-[#475569]">
                Expiring 7d: <strong className="text-[#111827]">{analytics.expiringSoonCount}</strong>
              </span>
            </div>
            <div className="mt-1.5 text-[11px] text-[#64748B]">
              Overdue: {analytics.overdueCount} · Changes requested: {analytics.changesRequestedCount}
            </div>
          </Card>
        </div>
      )}

      {/* Filter & Search Toolbar */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-lg">
            {QUO_TABS.map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setStatus(t);
                  setPage(1);
                }}
                className={`px-2.5 py-1.5 text-xs font-medium rounded-md cursor-pointer transition-colors ${
                  status === t ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
                }`}
              >
                {t}
              </button>
            ))}
          </div>

          <div className="relative w-full sm:w-64">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <Input
              className="pl-9"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder="Search quotation # or customer..."
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5 items-center">
          <Select
            value={customerId}
            onChange={(e) => {
              setCustomerId(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All Customers</option>
            {customers.map((c) => (
              <option key={c.id} value={c.id}>
                {c.businessName || c.customerName}
              </option>
            ))}
          </Select>

          <Select
            value={expiryFilter}
            onChange={(e) => {
              setExpiryFilter(e.target.value);
              setPage(1);
            }}
          >
            {EXPIRY_FILTERS.map((f) => (
              <option key={f.value} value={f.value}>
                {f.label}
              </option>
            ))}
          </Select>

          <Input
            type="date"
            value={dateFrom}
            title="Issue Date From"
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
          />

          <Input
            type="date"
            value={dateTo}
            title="Issue Date To"
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
          />

          <Select
            value={sortOption}
            onChange={(e) => {
              setSortOption(e.target.value);
              setPage(1);
            }}
          >
            {SORT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                Sort: {opt.label}
              </option>
            ))}
          </Select>

          <div className="flex justify-end">
            {hasActiveFilters && (
              <Button variant="secondary" size="sm" onClick={resetFilters}>
                <RotateCcw className="w-3.5 h-3.5" /> Reset
              </Button>
            )}
          </div>
        </div>
      </Card>

      {/* Quotations Table */}
      <Card>
        {isLoading ? (
          <div className="divide-y divide-slate-100">
            {Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="h-12 px-4 flex items-center gap-4 animate-pulse">
                <div className="h-3.5 w-28 bg-slate-100 rounded" />
                <div className="h-3.5 w-44 bg-slate-100 rounded" />
                <div className="h-3.5 w-20 bg-slate-100 rounded ml-auto" />
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <div className="py-12 px-6 text-center">
            <p className="text-sm font-medium text-[#111827]">No quotations found</p>
            <p className="text-xs text-[#64748B] mt-1 max-w-sm mx-auto">
              {hasActiveFilters
                ? 'Try clearing or adjusting your active filters.'
                : 'Create a quotation to send itemized GST estimates to your customers.'}
            </p>
            {canEdit && !hasActiveFilters && (
              <div className="mt-4">
                <Button onClick={() => navigate('/quotations/new')}>Create Quotation</Button>
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70">
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Quotation #</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Customer</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Issue Date</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Expiry Date</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Follow-up / Response</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Status</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap">Converted Invoice</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap text-right">Amount</th>
                    <th className="h-10 px-4 text-xs font-medium text-[#64748B] whitespace-nowrap text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((q) => (
                    <tr key={q.id} className="hover:bg-slate-50/80 transition-colors">
                      <td className="h-12 px-4 text-sm align-middle whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => navigate(`/quotations/${q.id}`)}
                          className="font-mono font-semibold text-[#2563EB] hover:underline cursor-pointer"
                        >
                          {q.quotationNumber}
                        </button>
                      </td>
                      <td className="h-12 px-4 text-sm align-middle font-medium text-[#111827]">
                        {q.customerName}
                      </td>
                      <td className="h-12 px-4 text-xs align-middle text-[#64748B] whitespace-nowrap">
                        {formatDate(q.issueDate)}
                      </td>
                      <td className="h-12 px-4 text-xs align-middle whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          <span className={q.isOverdue ? 'text-[#DC2626] font-semibold' : 'text-[#64748B]'}>
                            {formatDate(q.validUntil)}
                          </span>
                          {q.isOverdue && (
                            <span
                              title="Past Valid Until date"
                              className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-[#DC2626] bg-red-50 border border-red-200 px-1.5 py-0.5 rounded"
                            >
                              <AlertTriangle className="w-3 h-3" /> Overdue
                            </span>
                          )}
                          {!q.isOverdue && q.isExpiringSoon && (
                            <span
                              title={`Expires in ${q.daysUntilExpiry} day(s)`}
                              className="inline-flex items-center gap-0.5 text-[10px] font-semibold text-[#D97706] bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded"
                            >
                              <Clock className="w-3 h-3" /> {q.daysUntilExpiry === 0 ? 'Today' : `${q.daysUntilExpiry}d`}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="h-12 px-4 text-xs align-middle whitespace-nowrap">
                        <div className="flex flex-col gap-0.5">
                          {q.customerResponseStatus === 'ChangesRequested' && (
                            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#D97706]">
                              Changes Requested
                            </span>
                          )}
                          {q.followUpDate ? (
                            <span
                              className={`inline-flex items-center gap-1 text-[11px] ${
                                q.isFollowUpDue ? 'text-[#DC2626] font-semibold' : 'text-[#475569]'
                              }`}
                            >
                              <CalendarClock className="w-3 h-3" />
                              {formatDate(q.followUpDate)}
                            </span>
                          ) : q.customerResponseStatus !== 'ChangesRequested' ? (
                            <span className="text-[#94A3B8]">—</span>
                          ) : null}
                        </div>
                      </td>
                      <td className="h-12 px-4 text-sm align-middle whitespace-nowrap">
                        <StatusLabel status={q.status} />
                      </td>
                      <td className="h-12 px-4 text-xs align-middle whitespace-nowrap">
                        {q.convertedInvoiceId ? (
                          <button
                            type="button"
                            onClick={() => navigate(`/invoices/${q.convertedInvoiceId}`)}
                            className="inline-flex items-center gap-1 font-mono font-medium text-[#16A34A] hover:underline cursor-pointer"
                          >
                            {q.convertedInvoiceNumber || 'View Invoice'}
                            <ExternalLink className="w-3 h-3" />
                          </button>
                        ) : (
                          <span className="text-[#94A3B8]">—</span>
                        )}
                      </td>
                      <td className="h-12 px-4 text-sm align-middle text-right font-semibold tabular-nums whitespace-nowrap">
                        {formatINR(q.grandTotal)}
                      </td>
                      <td className="h-12 px-4 text-sm align-middle text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          {q.status === 'Draft' && !q.convertedInvoiceId && canEdit && (
                            <>
                              <button
                                type="button"
                                onClick={() => navigate(`/quotations/${q.id}/edit`)}
                                className="p-1.5 text-[#2563EB] hover:bg-blue-50 rounded-md cursor-pointer"
                                title="Edit Draft"
                              >
                                <Pencil className="w-4 h-4" />
                              </button>
                              <button
                                type="button"
                                onClick={() => sendMutation.mutate(q.id)}
                                className="p-1.5 text-[#2563EB] hover:bg-blue-50 rounded-md cursor-pointer"
                                title="Issue / Mark Sent"
                              >
                                <Send className="w-4 h-4" />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDraftToDelete(q)}
                                className="p-1.5 text-slate-400 hover:text-[#DC2626] hover:bg-red-50 rounded-md cursor-pointer"
                                title="Delete Draft"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </>
                          )}
                          {q.status === 'Accepted' && !q.convertedInvoiceId && canEdit && (
                            <button
                              type="button"
                              onClick={() => convertMutation.mutate(q.id)}
                              className="p-1.5 text-[#16A34A] hover:bg-green-50 rounded-md cursor-pointer"
                              title="Convert to Invoice"
                            >
                              <ArrowRightLeft className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => navigate(`/quotations/${q.id}`)}
                            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-slate-100 rounded-md cursor-pointer"
                            title="View Quotation"
                          >
                            <Eye className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => downloadDocumentPdf(q.id, 'quotation', `${q.quotationNumber}.pdf`)}
                            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
                            title="Download Original"
                            aria-label={`Download original quotation ${q.quotationNumber}`}
                          >
                            <Download className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => downloadDocumentPdf(q.id, 'quotation', `${q.quotationNumber}-DUPLICATE.pdf`, 'duplicate')}
                            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-blue-50 rounded-md cursor-pointer"
                            title="Download Duplicate"
                            aria-label={`Download duplicate quotation ${q.quotationNumber}`}
                          >
                            <Copy className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between px-4 py-3 border-t border-slate-100 text-xs text-[#64748B]">
              <span className="tabular-nums">
                Page {page} of {totalPages} · {total} quotation{total === 1 ? '' : 's'}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={page <= 1}
                  className="h-7 px-2.5 border border-slate-200 rounded-md hover:bg-slate-50 disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  Prev
                </button>
                <button
                  type="button"
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  className="h-7 px-2.5 border border-slate-200 rounded-md hover:bg-slate-50 disabled:opacity-40 inline-flex items-center gap-1 cursor-pointer"
                >
                  Next
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </>
        )}
      </Card>

      <Modal
        open={Boolean(draftToDelete)}
        onClose={() => setDraftToDelete(null)}
        title="Delete Draft Quotation"
        subtitle={draftToDelete ? `Are you sure you want to delete ${draftToDelete.quotationNumber}?` : ''}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDraftToDelete(null)}>Cancel</Button>
            <Button
              variant="danger"
              disabled={deleteDraftMutation.isPending}
              onClick={() => draftToDelete && deleteDraftMutation.mutate(draftToDelete.id)}
            >
              {deleteDraftMutation.isPending ? 'Deleting...' : 'Delete Draft'}
            </Button>
          </>
        }
      >
        <p className="text-sm text-[#475569]">
          This draft quotation will be permanently removed.
        </p>
      </Modal>
    </div>
  );
}
