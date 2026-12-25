import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  ArrowLeft,
  Download,
  Copy,
  Printer,
  MessageCircle,
  CreditCard,
  CheckCircle2,
  Ban,
  Lock,
  Pencil,
  Trash2,
  ArrowRightLeft,
  RotateCcw,
} from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatINR, formatDate } from '../../utils/formatters.js';
import { DocumentPreviewRenderer } from '../../components/DocumentPreviewRenderer.jsx';
import { WhatsAppShareModal } from '../../components/WhatsAppShareModal.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';
import { Modal } from '../../components/ui/Modal.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';

const PAYMENT_METHODS = ['Bank Transfer', 'UPI', 'Cash', 'Cheque', 'Card', 'Other'];

export function InvoiceDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);
  const canAdmin = ['Owner', 'Admin'].includes(activeRole);

  const todayIso = new Date().toISOString().slice(0, 10);

  const [shareOpen, setShareOpen] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [reverseTarget, setReverseTarget] = useState(null);
  const [reverseReason, setReverseReason] = useState('');

  const [payAmount, setPayAmount] = useState('');
  const [payDate, setPayDate] = useState(todayIso);
  const [payMethod, setPayMethod] = useState('Bank Transfer');
  const [payRef, setPayRef] = useState('');
  const [payNotes, setPayNotes] = useState('');

  const { data: inv, isLoading } = useQuery({
    queryKey: ['invoice-detail', id],
    queryFn: () => apiRequest(`/invoices/${id}`),
    enabled: Boolean(id),
  });

  const invalidateAllFinancialQueries = () => {
    queryClient.invalidateQueries({ queryKey: ['invoice-detail', id] });
    queryClient.invalidateQueries({ queryKey: ['invoices'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    queryClient.invalidateQueries({ queryKey: ['bill-history'] });
    queryClient.invalidateQueries({ queryKey: ['customer-docs'] });
    queryClient.invalidateQueries({ queryKey: ['reports'] });
  };

  const issueMutation = useMutation({
    mutationFn: () => apiRequest(`/invoices/${id}/issue`, { method: 'POST' }),
    onSuccess: (res) => {
      invalidateAllFinancialQueries();
      toast.success(`Issued as ${res.invoiceNumber}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteDraftMutation = useMutation({
    mutationFn: () => apiRequest(`/invoices/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      invalidateAllFinancialQueries();
      setDeleteOpen(false);
      toast.success(`Deleted draft ${res.invoiceNumber || ''}`);
      navigate('/invoices');
    },
    onError: (err) => toast.error(err.message),
  });

  const cancelMutation = useMutation({
    mutationFn: () => apiRequest(`/invoices/${id}/cancel`, { method: 'POST' }),
    onSuccess: () => {
      invalidateAllFinancialQueries();
      toast.success('Invoice cancelled');
    },
    onError: (err) => toast.error(err.message),
  });

  const paymentMutation = useMutation({
    mutationFn: (payload) =>
      apiRequest(`/invoices/${id}/payments`, { method: 'POST', body: payload }),
    onSuccess: (res) => {
      invalidateAllFinancialQueries();
      setPayOpen(false);
      setPayAmount('');
      setPayRef('');
      setPayNotes('');
      toast.success(`Payment recorded · Status: ${res.paymentStatus || res.status}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const reverseMutation = useMutation({
    mutationFn: ({ paymentId, reason }) =>
      apiRequest(`/invoices/${id}/payments/${paymentId}/reverse`, {
        method: 'POST',
        body: { reason },
      }),
    onSuccess: (res) => {
      invalidateAllFinancialQueries();
      setReverseTarget(null);
      setReverseReason('');
      toast.success(`Payment reversed · Invoice status: ${res.paymentStatus || res.status}`);
    },
    onError: (err) => toast.error(err.message),
  });

  if (isLoading || !inv) {
    return <div className="p-8 text-sm text-[#64748B]">Loading invoice snapshot...</div>;
  }

  const balanceDue =
    inv.outstandingBalance !== undefined
      ? Number(inv.outstandingBalance)
      : Math.max(0, Number(inv.grandTotal) - Number(inv.amountPaid));
  const taxBreakdowns = inv.snapshot?.taxBreakdowns || [];
  const payments = inv.payments || [];
  const displayStatus = inv.isOverdue ? 'Overdue' : inv.paymentStatus || inv.status;

  return (
    <div className="space-y-6 max-w-[1300px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4 no-print">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate('/invoices')}
            className="p-2 text-slate-500 hover:text-[#111827] bg-white border border-slate-200 rounded-lg cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h2 className="font-display text-xl font-bold text-[#111827] font-mono">{inv.invoiceNumber}</h2>
              <StatusLabel status={displayStatus} />
            </div>
            <div className="text-xs text-[#64748B] mt-0.5 flex flex-wrap items-center gap-2">
              <span>Date: {formatDate(inv.issueDate)}</span>
              <span>·</span>
              <span className={inv.isOverdue ? 'text-[#DC2626] font-medium' : ''}>
                Due: {formatDate(inv.dueDate)}
              </span>
              {inv.paymentTerms && (
                <>
                  <span>·</span>
                  <span>{inv.paymentTerms}</span>
                </>
              )}
              <span>·</span>
              <span>Place of Supply: {inv.placeOfSupply}</span>
              {inv.status !== 'Draft' && (
                <>
                  <span>·</span>
                  <span className="inline-flex items-center gap-1 text-[#111827]">
                    <Lock className="w-3 h-3" /> Immutable Snapshot
                  </span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {inv.sourceQuotationId && (
            <Button
              variant="secondary"
              onClick={() => navigate(`/quotations/${inv.sourceQuotationId}`)}
            >
              <ArrowRightLeft className="w-4 h-4" />
              From {inv.sourceQuotationNumber || 'Quotation'}
            </Button>
          )}
          {inv.status === 'Draft' && canEdit && (
            <>
              <Button variant="secondary" onClick={() => navigate(`/invoices/${inv.id}/edit`)}>
                <Pencil className="w-4 h-4" /> Edit Draft
              </Button>
              <Button onClick={() => issueMutation.mutate()} disabled={issueMutation.isPending}>
                <CheckCircle2 className="w-4 h-4" /> Issue Invoice
              </Button>
              <Button variant="danger" onClick={() => setDeleteOpen(true)}>
                <Trash2 className="w-4 h-4" /> Delete Draft
              </Button>
            </>
          )}
          {canEdit && !['Draft', 'Cancelled', 'Paid'].includes(inv.status) && balanceDue > 0 && (
            <Button
              variant="secondary"
              onClick={() => {
                setPayAmount(balanceDue.toFixed(2));
                setPayDate(todayIso);
                setPayMethod('Bank Transfer');
                setPayRef('');
                setPayNotes('');
                setPayOpen(true);
              }}
            >
              <CreditCard className="w-4 h-4" /> Record Payment
            </Button>
          )}
          <Button variant="secondary" onClick={async () => {
            try {
              await downloadDocumentPdf(inv.id, 'invoice', `${inv.invoiceNumber}.pdf`, 'original');
              toast.success(`Downloaded original ${inv.invoiceNumber}.pdf`);
            } catch (err) { toast.error(err.message); }
          }}>
            <Download className="w-4 h-4" /> Download Original
          </Button>
          <Button variant="secondary" onClick={async () => {
            try {
              await downloadDocumentPdf(inv.id, 'invoice', `${inv.invoiceNumber}-DUPLICATE.pdf`, 'duplicate');
              toast.success(`Downloaded duplicate ${inv.invoiceNumber}.pdf`);
            } catch (err) { toast.error(err.message); }
          }}>
            <Copy className="w-4 h-4" /> Download Duplicate
          </Button>
          <Button variant="secondary" onClick={() => window.print()}>
            <Printer className="w-4 h-4" /> Print
          </Button>
          <Button onClick={() => setShareOpen(true)}>
            <MessageCircle className="w-4 h-4" /> Share WhatsApp
          </Button>
          {canAdmin && inv.status !== 'Draft' && inv.status !== 'Cancelled' && inv.status !== 'Paid' && (
            <Button variant="danger" onClick={() => cancelMutation.mutate()} disabled={cancelMutation.isPending}>
              <Ban className="w-4 h-4" /> Cancel
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-8 bg-slate-100 border border-slate-200 rounded-xl p-6 overflow-auto print:bg-white print:border-0 print:p-0">
          {inv.templateVersion && (
            <DocumentPreviewRenderer
              template={inv.templateVersion}
              snapshot={inv.snapshot}
              documentNumber={inv.invoiceNumber}
              zoom={0.82}
            />
          )}
        </div>

        <div className="lg:col-span-4 space-y-4 no-print">
          <Card>
            <CardHeader title="Financial Summary" />
            <div className="p-5 space-y-2.5 text-sm">
              <div className="flex justify-between text-[#475569]">
                <span>Subtotal</span>
                <span className="font-mono tabular-nums">{formatINR(inv.subtotal)}</span>
              </div>
              {Number(inv.discountTotal) > 0 && (
                <div className="flex justify-between text-[#475569]">
                  <span>Discount</span>
                  <span className="font-mono tabular-nums text-[#DC2626]">-{formatINR(inv.discountTotal)}</span>
                </div>
              )}
              <div className="flex justify-between text-[#475569]">
                <span>Grand Total</span>
                <span className="font-mono font-semibold text-[#111827] tabular-nums">{formatINR(inv.grandTotal)}</span>
              </div>
              <div className="flex justify-between text-[#16A34A]">
                <span>Amount Paid</span>
                <span className="font-mono font-semibold tabular-nums">{formatINR(inv.amountPaid)}</span>
              </div>
              <div className="flex justify-between pt-2 border-t border-slate-100 font-semibold">
                <span>Outstanding Balance</span>
                <span className={`font-mono tabular-nums ${inv.isOverdue ? 'text-[#DC2626]' : balanceDue > 0 ? 'text-[#D97706]' : 'text-[#16A34A]'}`}>
                  {formatINR(balanceDue)}
                </span>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Payment History"
              subtitle={`${payments.filter((p) => p.status === 'Posted').length} posted payment(s)`}
            />
            <div className="divide-y divide-slate-100">
              {payments.map((p) => (
                <div key={p.id} className="px-5 py-3 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold text-[#111827] tabular-nums">
                        {formatINR(p.amount)}
                      </span>
                      <StatusLabel status={p.status} />
                    </div>
                    <span className="font-mono text-[#64748B]">{formatDate(p.paymentDate)}</span>
                  </div>
                  <div className="text-[#475569] flex flex-wrap items-center justify-between gap-2">
                    <span>
                      {p.paymentMethod}
                      {p.referenceNumber ? ` · Ref: ${p.referenceNumber}` : ''}
                    </span>
                    {p.status === 'Posted' && canAdmin && inv.status !== 'Cancelled' && (
                      <button
                        type="button"
                        onClick={() => {
                          setReverseTarget(p);
                          setReverseReason('');
                        }}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-[#DC2626] hover:underline cursor-pointer"
                      >
                        <RotateCcw className="w-3 h-3" /> Reverse
                      </button>
                    )}
                  </div>
                  {p.notes && <div className="text-[#64748B]">{p.notes}</div>}
                  <div className="text-[11px] text-[#94A3B8]">
                    Recorded by {p.recordedByName || 'System'}
                    {p.status === 'Reversed' && p.reversalReason ? ` · Reversed: ${p.reversalReason}` : ''}
                  </div>
                </div>
              ))}
              {!payments.length && (
                <div className="px-5 py-4 text-xs text-[#64748B]">
                  No payments recorded yet.
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="Tax Breakdown" subtitle={inv.isGst ? 'GST Compliant Summary' : 'Non-GST Bill'} />
            <div className="p-5 space-y-2 text-xs">
              <div className="flex justify-between"><span>Taxable Value</span><span className="font-mono tabular-nums">{formatINR(inv.taxableTotal)}</span></div>
              <div className="flex justify-between"><span>CGST</span><span className="font-mono tabular-nums">{formatINR(inv.cgstTotal)}</span></div>
              <div className="flex justify-between"><span>SGST</span><span className="font-mono tabular-nums">{formatINR(inv.sgstTotal)}</span></div>
              <div className="flex justify-between"><span>IGST</span><span className="font-mono tabular-nums">{formatINR(inv.igstTotal)}</span></div>
              {taxBreakdowns.length > 0 && (
                <div className="pt-3 mt-2 border-t border-slate-100 space-y-1.5">
                  <div className="font-semibold text-[#475569]">By HSN/SAC Rate</div>
                  {taxBreakdowns.map((tb, idx) => (
                    <div key={idx} className="flex justify-between text-[11px] text-[#64748B]">
                      <span className="font-mono">{tb.hsnSac || 'N/A'} @ {tb.gstRate}%</span>
                      <span className="font-mono tabular-nums">{formatINR(tb.totalTax)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>

      {/* Record Payment Modal */}
      <Modal
        open={payOpen}
        onClose={() => setPayOpen(false)}
        title="Record Invoice Payment"
        subtitle={`Remaining balance on ${inv.invoiceNumber}: ${formatINR(balanceDue)}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            paymentMutation.mutate({
              amount: Number(payAmount),
              paymentDate: payDate,
              paymentMethod: payMethod,
              referenceNumber: payRef.trim(),
              notes: payNotes.trim(),
            });
          }}
          className="space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Payment Amount (INR)" required>
              <Input
                type="number"
                step="0.01"
                min="0.01"
                max={balanceDue}
                required
                value={payAmount}
                onChange={(e) => setPayAmount(e.target.value)}
                className="font-mono tabular-nums"
              />
            </Field>
            <Field label="Payment Date" required>
              <Input
                type="date"
                required
                value={payDate}
                onChange={(e) => setPayDate(e.target.value)}
                className="font-mono"
              />
            </Field>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Payment Method" required>
              <Select value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                {PAYMENT_METHODS.map((m) => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </Select>
            </Field>
            <Field label="Reference / UTR / Cheque #">
              <Input
                value={payRef}
                onChange={(e) => setPayRef(e.target.value)}
                placeholder="Reference Number"
                className="font-mono"
              />
            </Field>
          </div>
          <Field label="Notes (Optional)">
            <Textarea
              rows={2}
              value={payNotes}
              onChange={(e) => setPayNotes(e.target.value)}
              placeholder="Advance installment, bank clearing remarks..."
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setPayOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={paymentMutation.isPending}>
              {paymentMutation.isPending ? 'Recording...' : 'Record Payment'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Reverse Payment Modal */}
      <Modal
        open={Boolean(reverseTarget)}
        onClose={() => setReverseTarget(null)}
        title="Reverse Recorded Payment"
        subtitle={
          reverseTarget
            ? `Reverse ${formatINR(reverseTarget.amount)} (${reverseTarget.paymentMethod}) recorded on ${formatDate(reverseTarget.paymentDate)}`
            : ''
        }
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!reverseTarget) return;
            reverseMutation.mutate({ paymentId: reverseTarget.id, reason: reverseReason.trim() });
          }}
          className="space-y-4"
        >
          <p className="text-xs text-[#475569]">
            Reversing this payment preserves the ledger entry for auditability and recalculates the invoice paid total and status.
          </p>
          <Field label="Reason for Reversal" required>
            <Textarea
              rows={2}
              required
              value={reverseReason}
              onChange={(e) => setReverseReason(e.target.value)}
              placeholder="e.g. Cheque bounced, duplicate entry, wrong invoice..."
            />
          </Field>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setReverseTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" disabled={reverseMutation.isPending}>
              {reverseMutation.isPending ? 'Reversing...' : 'Confirm Reversal'}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        title="Delete Draft Invoice"
        subtitle={`Are you sure you want to delete ${inv.invoiceNumber}?`}
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleteOpen(false)}>Cancel</Button>
            <Button
              variant="danger"
              disabled={deleteDraftMutation.isPending}
              onClick={() => deleteDraftMutation.mutate()}
            >
              {deleteDraftMutation.isPending ? 'Deleting...' : 'Delete Draft'}
            </Button>
          </>
        }
      >
        <p className="text-sm text-[#475569]">
          This action permanently deletes the draft invoice. Issued invoices cannot be deleted.
        </p>
      </Modal>

      <WhatsAppShareModal
        open={shareOpen}
        onClose={() => setShareOpen(false)}
        documentId={inv.id}
        documentNumber={inv.invoiceNumber}
        kind="invoice"
        defaultPhone={inv.snapshot?.customer?.phone || ''}
      />
    </div>
  );
}
