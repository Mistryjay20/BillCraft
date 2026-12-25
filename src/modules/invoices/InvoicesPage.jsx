import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Plus, Search, Eye, Download, Copy, CheckCircle, Pencil, Trash2 } from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input } from '../../components/ui/Input.jsx';
import { DataTable } from '../../components/ui/DataTable.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

const STATUS_TABS = ['All', 'Draft', 'Issued', 'Unpaid', 'Partially Paid', 'Paid', 'Overdue', 'Cancelled'];

export function InvoicesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);

  const [status, setStatus] = useState('All');
  const [search, setSearch] = useState('');
  const [draftToDelete, setDraftToDelete] = useState(null);

  const { data, isLoading } = useQuery({
    queryKey: ['invoices', activeOrgId, status, search],
    queryFn: () =>
      apiRequest(`/invoices?status=${encodeURIComponent(status)}&search=${encodeURIComponent(search)}`),
    enabled: Boolean(activeOrgId),
  });

  const issueMutation = useMutation({
    mutationFn: (id) => apiRequest(`/invoices/${id}/issue`, { method: 'POST' }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      toast.success(`Issued invoice ${res.invoiceNumber}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteDraftMutation = useMutation({
    mutationFn: (id) => apiRequest(`/invoices/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      setDraftToDelete(null);
      toast.success(`Deleted draft ${res.invoiceNumber || ''}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const columns = [
    {
      accessorKey: 'invoiceNumber',
      header: 'Invoice #',
      cell: ({ row }) => (
        <button
          type="button"
          onClick={() => navigate(`/invoices/${row.original.id}`)}
          className="font-mono font-semibold text-[#2563EB] hover:underline cursor-pointer"
        >
          {row.original.invoiceNumber}
        </button>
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
      cell: ({ row }) => <span className="text-xs text-[#64748B] font-mono">{formatDate(row.original.issueDate)}</span>,
    },
    {
      accessorKey: 'dueDate',
      header: 'Due Date',
      cell: ({ row }) => (
        <span className={`text-xs font-mono ${row.original.isOverdue ? 'text-[#DC2626] font-semibold' : 'text-[#64748B]'}`}>
          {formatDate(row.original.dueDate)}
        </span>
      ),
    },
    {
      accessorKey: 'status',
      header: 'Status',
      cell: ({ row }) => {
        const displayStatus = row.original.isOverdue ? 'Overdue' : (row.original.paymentStatus || row.original.status);
        return <StatusLabel status={displayStatus} />;
      },
    },
    {
      accessorKey: 'grandTotal',
      header: 'Amount',
      meta: { align: 'right' },
      cell: ({ row }) => {
        const balance = Number(row.original.outstandingBalance ?? Math.max(0, Number(row.original.grandTotal) - Number(row.original.amountPaid)));
        return (
          <div className="text-right tabular-nums">
            <div className="font-semibold text-[#111827]">{formatINR(row.original.grandTotal)}</div>
            {row.original.status !== 'Draft' && row.original.status !== 'Cancelled' && balance > 0 && (
              <div className={`text-[11px] ${row.original.isOverdue ? 'text-[#DC2626]' : 'text-[#D97706]'}`}>
                Due: {formatINR(balance)}
              </div>
            )}
            {row.original.amountPaid > 0 && balance === 0 && (
              <div className="text-[11px] text-[#16A34A]">Paid in full</div>
            )}
          </div>
        );
      },
    },
    {
      id: 'actions',
      header: '',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="inline-flex items-center gap-1">
          {row.original.status === 'Draft' && canEdit && (
            <>
              <button
                type="button"
                onClick={() => navigate(`/invoices/${row.original.id}/edit`)}
                className="p-1.5 text-[#2563EB] hover:bg-blue-50 rounded-md cursor-pointer"
                title="Edit Draft"
              >
                <Pencil className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => issueMutation.mutate(row.original.id)}
                className="p-1.5 text-[#16A34A] hover:bg-green-50 rounded-md cursor-pointer"
                title="Issue Invoice"
              >
                <CheckCircle className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setDraftToDelete(row.original)}
                className="p-1.5 text-slate-400 hover:text-[#DC2626] hover:bg-red-50 rounded-md cursor-pointer"
                title="Delete Draft"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => navigate(`/invoices/${row.original.id}`)}
            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-slate-100 rounded-md cursor-pointer"
            title="View Invoice"
          >
            <Eye className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => downloadDocumentPdf(row.original.id, 'invoice', `${row.original.invoiceNumber}.pdf`)}
            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
            title="Download Original"
            aria-label={`Download original invoice ${row.original.invoiceNumber}`}
          >
            <Download className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => downloadDocumentPdf(row.original.id, 'invoice', `${row.original.invoiceNumber}-DUPLICATE.pdf`, 'duplicate')}
            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-blue-50 rounded-md cursor-pointer"
            title="Download Duplicate"
            aria-label={`Download duplicate invoice ${row.original.invoiceNumber}`}
          >
            <Copy className="w-4 h-4" />
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Invoices</h2>
          <p className="text-sm text-[#64748B]">Create GST/Non-GST invoices, track overdue receivables, record payments, and export PDFs.</p>
        </div>
        {canEdit && (
          <Button onClick={() => navigate('/invoices/new')}>
            <Plus className="w-4 h-4" />
            Create Invoice
          </Button>
        )}
      </div>

      <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1 p-1 bg-slate-100 rounded-lg">
          {STATUS_TABS.map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setStatus(t)}
              className={`px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer transition-colors ${
                status === t ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
              }`}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="relative w-64">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search invoice # or customer..."
          />
        </div>
      </Card>

      <Card>
        <DataTable
          columns={columns}
          data={data?.items || []}
          isLoading={isLoading}
          emptyTitle="No invoices found"
          emptyDescription="Generate your first GST or Non-GST invoice using your saved templates."
          emptyAction={canEdit ? <Button onClick={() => navigate('/invoices/new')}>Create Invoice</Button> : null}
        />
      </Card>

      <Modal
        open={Boolean(draftToDelete)}
        onClose={() => setDraftToDelete(null)}
        title="Delete Draft Invoice"
        subtitle={draftToDelete ? `Are you sure you want to delete ${draftToDelete.invoiceNumber}?` : ''}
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
          This draft invoice will be permanently removed. Issued invoices remain locked and immutable.
        </p>
      </Modal>
    </div>
  );
}
