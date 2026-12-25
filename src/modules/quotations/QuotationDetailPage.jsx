import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  ArrowLeft,
  Download,
  Copy,
  Printer,
  MessageCircle,
  ArrowRightLeft,
  Pencil,
  Trash2,
  Send,
  CheckCircle2,
  XCircle,
  Clock,
  Ban,
  ExternalLink,
  Link2,
  ShieldOff,
  CalendarClock,
  History,
  AlertTriangle,
  MessageSquareWarning,
} from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatDate, formatINR } from '../../utils/formatters.js';
import { DocumentPreviewRenderer } from '../../components/DocumentPreviewRenderer.jsx';
import { WhatsAppShareModal } from '../../components/WhatsAppShareModal.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

export function QuotationDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);
  const canManageSensitive = ['Owner', 'Admin'].includes(activeRole);

  const [shareOpen, setShareOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [cancelReason, setCancelReason] = useState('');

  // Follow-up state
  const [followUpDate, setFollowUpDate] = useState('');
  const [followUpNotes, setFollowUpNotes] = useState('');

  // Share link state
  const [linkExpiryDays, setLinkExpiryDays] = useState(14);
  const [allowPdfDownload, setAllowPdfDownload] = useState(true);
  const [latestCreatedLink, setLatestCreatedLink] = useState(null);

  const { data: quo, isLoading } = useQuery({
    queryKey: ['quotation-detail', id],
    queryFn: () => apiRequest(`/quotations/${id}`),
    enabled: Boolean(id),
  });

  const { data: historyData } = useQuery({
    queryKey: ['quotation-history', id],
    queryFn: () => apiRequest(`/quotations/${id}/history`),
    enabled: Boolean(id),
  });

  const { data: shareLinksData } = useQuery({
    queryKey: ['quotation-share-links', id],
    queryFn: () => apiRequest(`/quotations/${id}/share-links`),
    enabled: Boolean(id),
  });

  useEffect(() => {
    if (!quo) return;
    setFollowUpDate(quo.followUpDate || '');
    setFollowUpNotes(quo.followUpNotes || '');
  }, [quo?.id, quo?.followUpDate, quo?.followUpNotes]);

  const invalidateQuotation = () => {
    queryClient.invalidateQueries({ queryKey: ['quotation-detail', id] });
    queryClient.invalidateQueries({ queryKey: ['quotation-history', id] });
    queryClient.invalidateQueries({ queryKey: ['quotation-share-links', id] });
    queryClient.invalidateQueries({ queryKey: ['quotations'] });
    queryClient.invalidateQueries({ queryKey: ['quotation-analytics'] });
    queryClient.invalidateQueries({ queryKey: ['dashboard'] });
  };

  const transitionMutation = useMutation({
    mutationFn: ({ status, reason }) =>
      apiRequest(`/quotations/${id}/transition`, { method: 'POST', body: { status, reason } }),
    onSuccess: (res) => {
      invalidateQuotation();
      setCancelOpen(false);
      setCancelReason('');
      toast.success(`Quotation status updated to ${res.status}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const convertMutation = useMutation({
    mutationFn: () => apiRequest(`/quotations/${id}/convert`, { method: 'POST' }),
    onSuccess: (res) => {
      invalidateQuotation();
      queryClient.invalidateQueries({ queryKey: ['invoices'] });
      toast.success(`Converted to Invoice ${res.invoiceNumber}`);
      navigate(`/invoices/${res.invoiceId}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteDraftMutation = useMutation({
    mutationFn: () => apiRequest(`/quotations/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      invalidateQuotation();
      setDeleteOpen(false);
      toast.success(`Deleted draft ${res.quotationNumber || ''}`);
      navigate('/quotations');
    },
    onError: (err) => toast.error(err.message),
  });

  const followUpMutation = useMutation({
    mutationFn: (payload) =>
      apiRequest(`/quotations/${id}/follow-up`, { method: 'PUT', body: payload }),
    onSuccess: () => {
      invalidateQuotation();
      toast.success('Follow-up schedule updated');
    },
    onError: (err) => toast.error(err.message),
  });

  const createShareLinkMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/quotations/${id}/share-links`, {
        method: 'POST',
        body: { expiresInDays: Number(linkExpiryDays || 14), allowPdfDownload },
      }),
    onSuccess: (res) => {
      invalidateQuotation();
      setLatestCreatedLink(res);
      toast.success('Secure customer share link generated');
    },
    onError: (err) => toast.error(err.message),
  });

  const revokeShareLinkMutation = useMutation({
    mutationFn: (linkId) =>
      apiRequest(`/quotations/${id}/share-links/${linkId}`, { method: 'DELETE' }),
    onSuccess: () => {
      invalidateQuotation();
      toast.success('Share link revoked');
    },
    onError: (err) => toast.error(err.message),
  });

  if (isLoading || !quo) {
    return <div className="p-8 text-sm text-[#64748B]">Loading quotation...</div>;
  }

  const allowedNext = quo.allowedNextStatuses || [];
  const isTerminal = ['Rejected', 'Expired', 'Cancelled', 'Converted to Invoice'].includes(quo.status) || Boolean(quo.convertedInvoiceId);
  const canCreateShareLink = ['Sent', 'Accepted', 'Converted to Invoice'].includes(quo.status);
  const canEditFollowUp = !['Cancelled', 'Converted to Invoice'].includes(quo.status) && !quo.convertedInvoiceId;
  const shareFullUrl = latestCreatedLink?.sharePath
    ? `${window.location.origin}${latestCreatedLink.sharePath}`
    : '';

  const copyShareUrl = async () => {
    if (!shareFullUrl) return;
    try {
      await navigator.clipboard.writeText(shareFullUrl);
      toast.success('Share link copied to clipboard');
    } catch {
      toast.info(shareFullUrl);
    }
  };

  const historyItems = historyData?.history || [];
  const responseItems = historyData?.responses || [];
  const shareLinks = shareLinksData?.items || [];

  return (
    <div className="space-y-6 max-w-[1300px] mx-auto">
      {/* Header & Lifecycle Actions */}
      <div className="flex flex-wrap items-center justify-between gap-4 no-print">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate('/quotations')}
            className="p-2 text-slate-500 hover:text-[#111827] bg-white border border-slate-200 rounded-lg cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h2 className="font-display text-xl font-bold text-[#111827] font-mono">{quo.quotationNumber}</h2>
              <StatusLabel status={quo.status} />
              {quo.customerResponseStatus === 'ChangesRequested' && quo.status === 'Sent' && (
                <StatusLabel status="ChangesRequested" />
              )}
            </div>
            <div className="text-xs text-[#64748B] mt-0.5 flex flex-wrap items-center gap-2">
              <span>Issued: {formatDate(quo.issueDate)}</span>
              <span>·</span>
              <span>Valid Until: {formatDate(quo.validUntil)}</span>
              {quo.paymentTerms && (
                <>
                  <span>·</span>
                  <span>{quo.paymentTerms}</span>
                </>
              )}
              <span>·</span>
              <span>Place of Supply: {quo.placeOfSupply}</span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {quo.status === 'Draft' && !quo.convertedInvoiceId && canEdit && (
            <>
              <Button variant="secondary" onClick={() => navigate(`/quotations/${quo.id}/edit`)}>
                <Pencil className="w-4 h-4" /> Edit Draft
              </Button>
              <Button onClick={() => transitionMutation.mutate({ status: 'Sent' })} disabled={transitionMutation.isPending}>
                <Send className="w-4 h-4" /> Issue Quotation
              </Button>
              <Button variant="danger" onClick={() => setDeleteOpen(true)}>
                <Trash2 className="w-4 h-4" /> Delete Draft
              </Button>
            </>
          )}
          {quo.status === 'Sent' && !quo.convertedInvoiceId && canEdit && (
            <>
              <Button
                variant="secondary"
                onClick={() => transitionMutation.mutate({ status: 'Accepted' })}
                disabled={transitionMutation.isPending}
              >
                <CheckCircle2 className="w-4 h-4 text-[#16A34A]" /> Mark Accepted
              </Button>
              <Button
                variant="secondary"
                onClick={() => transitionMutation.mutate({ status: 'Rejected' })}
                disabled={transitionMutation.isPending}
              >
                <XCircle className="w-4 h-4 text-[#DC2626]" /> Mark Rejected
              </Button>
              {quo.isOverdue && (
                <Button
                  variant="secondary"
                  onClick={() => transitionMutation.mutate({ status: 'Expired' })}
                  disabled={transitionMutation.isPending}
                >
                  <Clock className="w-4 h-4 text-[#D97706]" /> Mark Expired
                </Button>
              )}
            </>
          )}
          {quo.status === 'Accepted' && !quo.convertedInvoiceId && canEdit && (
            <Button onClick={() => convertMutation.mutate()} disabled={convertMutation.isPending}>
              <ArrowRightLeft className="w-4 h-4" /> Convert to Invoice
            </Button>
          )}
          {allowedNext.includes('Cancelled') && canManageSensitive && (
            <Button variant="secondary" onClick={() => setCancelOpen(true)}>
              <Ban className="w-4 h-4 text-[#DC2626]" /> Cancel
            </Button>
          )}
          {quo.convertedInvoiceId && (
            <Button variant="secondary" onClick={() => navigate(`/invoices/${quo.convertedInvoiceId}`)}>
              <ExternalLink className="w-4 h-4" />
              {quo.convertedInvoiceNumber ? `Invoice ${quo.convertedInvoiceNumber}` : 'View Converted Invoice'}
            </Button>
          )}
          <Button variant="secondary" onClick={async () => {
            try {
              await downloadDocumentPdf(quo.id, 'quotation', `${quo.quotationNumber}.pdf`, 'original');
              toast.success(`Downloaded original ${quo.quotationNumber}.pdf`);
            } catch (err) { toast.error(err.message); }
          }}>
            <Download className="w-4 h-4" /> Download Original
          </Button>
          <Button variant="secondary" onClick={async () => {
            try {
              await downloadDocumentPdf(quo.id, 'quotation', `${quo.quotationNumber}-DUPLICATE.pdf`, 'duplicate');
              toast.success(`Downloaded duplicate ${quo.quotationNumber}.pdf`);
            } catch (err) { toast.error(err.message); }
          }}>
            <Copy className="w-4 h-4" /> Download Duplicate
          </Button>
          <Button variant="secondary" onClick={() => window.print()}>
            <Printer className="w-4 h-4" /> Print
          </Button>
          <Button variant="secondary" onClick={() => setShareOpen(true)}>
            <MessageCircle className="w-4 h-4" /> WhatsApp
          </Button>
        </div>
      </div>

      {/* Contextual Alerts */}
      {quo.isOverdue && (
        <div className="p-3.5 bg-red-50 border border-red-200 rounded-xl flex flex-wrap items-center justify-between gap-3 text-xs text-[#991B1B] no-print">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              This quotation passed its <strong>Valid Until</strong> date ({formatDate(quo.validUntil)}). Mark it Expired or follow up with the customer.
            </span>
          </div>
          {canEdit && (
            <Button
              size="sm"
              variant="secondary"
              onClick={() => transitionMutation.mutate({ status: 'Expired', reason: 'Overdue past Valid Until date' })}
              disabled={transitionMutation.isPending}
            >
              Mark Expired
            </Button>
          )}
        </div>
      )}

      {!quo.isOverdue && quo.isExpiringSoon && (
        <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-center gap-2.5 text-xs text-[#92400E] no-print">
          <Clock className="w-4 h-4 shrink-0" />
          <span>
            Expiring soon: valid for{' '}
            <strong>{quo.daysUntilExpiry === 0 ? 'today only' : `${quo.daysUntilExpiry} more day(s)`}</strong> (until{' '}
            {formatDate(quo.validUntil)}).
          </span>
        </div>
      )}

      {quo.customerResponseStatus === 'ChangesRequested' && quo.status === 'Sent' && (
        <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-2.5 text-xs text-[#92400E] no-print">
          <MessageSquareWarning className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">Customer Requested Changes</div>
            {responseItems[0]?.comment && (
              <div className="mt-0.5">
                &ldquo;{responseItems[0].comment}&rdquo; — <strong>{responseItems[0].responderName}</strong>
              </div>
            )}
          </div>
        </div>
      )}

      {quo.status === 'Cancelled' && (
        <div className="p-3.5 bg-slate-100 border border-slate-200 rounded-xl flex items-center gap-2.5 text-xs text-[#475569] no-print">
          <Ban className="w-4 h-4 text-[#DC2626] shrink-0" />
          <span>
            Quotation Cancelled{quo.cancellationReason ? `: ${quo.cancellationReason}` : '.'}
          </span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-8 space-y-6">
          <div className="bg-slate-100 border border-slate-200 rounded-xl p-6 overflow-auto print:bg-white print:border-0 print:p-0">
            {quo.templateVersion && (
              <DocumentPreviewRenderer
                template={quo.templateVersion}
                snapshot={quo.snapshot}
                documentNumber={quo.quotationNumber}
                zoom={0.82}
              />
            )}
          </div>

          {/* Status History & Customer Response Timeline */}
          <Card className="no-print">
            <CardHeader
              title="Lifecycle History & Customer Responses"
              subtitle="Audit-ready timeline of status changes, share links, customer feedback, and conversion."
            />
            <div className="p-5">
              {historyItems.length === 0 ? (
                <p className="text-xs text-[#64748B]">No lifecycle events recorded yet.</p>
              ) : (
                <div className="space-y-3">
                  {historyItems.map((h) => (
                    <div key={h.id} className="flex items-start justify-between gap-3 pb-3 border-b border-slate-100 last:border-b-0 last:pb-0 text-xs">
                      <div className="flex items-start gap-2.5">
                        <History className="w-3.5 h-3.5 text-[#2563EB] mt-0.5 shrink-0" />
                        <div>
                          <div className="font-medium text-[#111827]">
                            {h.eventType === 'created' && `Created as ${h.toStatus}`}
                            {h.eventType === 'status_changed' && `${h.fromStatus} → ${h.toStatus}`}
                            {h.eventType === 'converted_to_invoice' && `Converted to Invoice (${h.metadata?.invoiceNumber || ''})`}
                            {h.eventType === 'customer_response' && `Customer Response: ${h.toStatus}`}
                            {h.eventType === 'customer_changes_requested' && 'Customer Requested Changes'}
                            {h.eventType === 'follow_up_updated' && 'Follow-up Scheduled'}
                            {h.eventType === 'follow_up_logged' && 'Follow-up Attempt Logged'}
                            {h.eventType === 'share_link_created' && 'Customer Share Link Created'}
                            {h.eventType === 'share_link_revoked' && 'Customer Share Link Revoked'}
                          </div>
                          {h.reason && <div className="text-[#475569] mt-0.5">{h.reason}</div>}
                          <div className="text-[11px] text-[#64748B] mt-0.5">
                            By {h.actorName} ({h.changedByType === 'customer_public' ? 'Customer Portal' : h.changedByType})
                          </div>
                        </div>
                      </div>
                      <span className="text-[11px] text-[#64748B] whitespace-nowrap">
                        {formatDate(h.createdAt, 'dd MMM yyyy, HH:mm')}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>

        {/* Right Sidebar: Financial Summary, Status, Follow-ups, Share Links */}
        <div className="lg:col-span-4 space-y-4 no-print">
          <Card>
            <CardHeader title="Financial Summary" subtitle={quo.isGst ? 'GST Estimate' : 'Non-GST Estimate'} />
            <div className="p-5 space-y-2 text-sm">
              <div className="flex justify-between text-[#475569]">
                <span>Subtotal</span>
                <span className="font-mono tabular-nums">{formatINR(quo.subtotal)}</span>
              </div>
              {Number(quo.discountTotal) > 0 && (
                <div className="flex justify-between text-[#475569]">
                  <span>Discount</span>
                  <span className="font-mono tabular-nums text-[#DC2626]">-{formatINR(quo.discountTotal)}</span>
                </div>
              )}
              <div className="flex justify-between text-[#475569]">
                <span>Taxable Value</span>
                <span className="font-mono tabular-nums">{formatINR(quo.taxableTotal)}</span>
              </div>
              {quo.isGst && (
                <div className="flex justify-between text-xs text-[#64748B]">
                  <span>CGST / SGST / IGST</span>
                  <span className="font-mono tabular-nums">
                    {formatINR(quo.cgstTotal)} / {formatINR(quo.sgstTotal)} / {formatINR(quo.igstTotal)}
                  </span>
                </div>
              )}
              <div className="flex justify-between pt-2 border-t border-slate-100 font-semibold">
                <span>Grand Total</span>
                <span className="font-mono tabular-nums text-[#2563EB]">{formatINR(quo.grandTotal)}</span>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Lifecycle Actions"
              subtitle={isTerminal ? 'Quotation is in a terminal state.' : 'Valid transitions enforced automatically.'}
            />
            <div className="p-5 space-y-2.5">
              <div className="flex items-center justify-between text-xs text-[#64748B]">
                <span>Current Status</span>
                <StatusLabel status={quo.status} />
              </div>
              {quo.status === 'Accepted' && !quo.convertedInvoiceId && canEdit && (
                <Button className="w-full justify-center" onClick={() => convertMutation.mutate()} disabled={convertMutation.isPending}>
                  <ArrowRightLeft className="w-4 h-4" /> Convert to Official Invoice
                </Button>
              )}
              {quo.convertedInvoiceId && (
                <Button
                  variant="secondary"
                  className="w-full justify-center"
                  onClick={() => navigate(`/invoices/${quo.convertedInvoiceId}`)}
                >
                  <ExternalLink className="w-4 h-4" />
                  Converted to {quo.convertedInvoiceNumber || 'Invoice'}
                </Button>
              )}
              {!isTerminal && canEdit && allowedNext.length > 0 && (
                <div className="pt-1 flex flex-wrap gap-2">
                  {allowedNext
                    .filter((s) => s !== 'Cancelled')
                    .map((nextStatus) => (
                      <Button
                        key={nextStatus}
                        size="sm"
                        variant="secondary"
                        disabled={transitionMutation.isPending}
                        onClick={() => transitionMutation.mutate({ status: nextStatus })}
                      >
                        Move to {nextStatus}
                      </Button>
                    ))}
                </div>
              )}
            </div>
          </Card>

          {/* Follow-up Scheduler */}
          <Card>
            <CardHeader
              title="Follow-Up Management"
              subtitle={`Follow-ups logged: ${quo.followUpCount || 0}${quo.lastFollowUpAt ? ` · Last: ${formatDate(quo.lastFollowUpAt)}` : ''}`}
            />
            <div className="p-5 space-y-3">
              <Field label="Next Follow-Up Date">
                <Input
                  type="date"
                  disabled={!canEdit || !canEditFollowUp}
                  value={followUpDate}
                  onChange={(e) => setFollowUpDate(e.target.value)}
                />
              </Field>
              <Field label="Follow-Up Notes">
                <Textarea
                  rows={2}
                  disabled={!canEdit || !canEditFollowUp}
                  value={followUpNotes}
                  onChange={(e) => setFollowUpNotes(e.target.value)}
                  placeholder="Call summary, pricing feedback, next step..."
                />
              </Field>
              {canEdit && canEditFollowUp && (
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={followUpMutation.isPending}
                    onClick={() =>
                      followUpMutation.mutate({
                        followUpDate: followUpDate || null,
                        followUpNotes,
                        markFollowedUp: false,
                      })
                    }
                  >
                    <CalendarClock className="w-3.5 h-3.5" /> Save Reminder
                  </Button>
                  <Button
                    size="sm"
                    disabled={followUpMutation.isPending}
                    onClick={() =>
                      followUpMutation.mutate({
                        followUpDate: followUpDate || null,
                        followUpNotes,
                        markFollowedUp: true,
                      })
                    }
                  >
                    Log Follow-up
                  </Button>
                </div>
              )}
            </div>
          </Card>

          {/* Secure Customer Share Links */}
          <Card>
            <CardHeader
              title="Customer Share Portal"
              subtitle="Generate secure token links so customers can view, download PDF, and respond online."
            />
            <div className="p-5 space-y-3">
              {canEdit && (
                <>
                  {!canCreateShareLink ? (
                    <p className="text-xs text-[#64748B]">
                      Issue this quotation to <strong>Sent</strong> before creating a customer share link.
                    </p>
                  ) : (
                    <div className="space-y-2.5">
                      <div className="grid grid-cols-2 gap-2 items-center">
                        <Select value={linkExpiryDays} onChange={(e) => setLinkExpiryDays(Number(e.target.value))}>
                          <option value={7}>Expires in 7 days</option>
                          <option value={14}>Expires in 14 days</option>
                          <option value={30}>Expires in 30 days</option>
                          <option value={60}>Expires in 60 days</option>
                        </Select>
                        <label className="inline-flex items-center gap-1.5 text-xs text-[#475569] cursor-pointer">
                          <input
                            type="checkbox"
                            checked={allowPdfDownload}
                            onChange={(e) => setAllowPdfDownload(e.target.checked)}
                          />
                          Allow PDF
                        </label>
                      </div>
                      <Button
                        size="sm"
                        className="w-full justify-center"
                        disabled={createShareLinkMutation.isPending}
                        onClick={() => createShareLinkMutation.mutate()}
                      >
                        <Link2 className="w-3.5 h-3.5" />
                        {createShareLinkMutation.isPending ? 'Generating...' : 'Generate Secure Share Link'}
                      </Button>
                    </div>
                  )}
                </>
              )}

              {latestCreatedLink && shareFullUrl && (
                <div className="p-3 bg-blue-50 border border-blue-200 rounded-lg space-y-2 text-xs">
                  <div className="font-semibold text-[#1E40AF]">New Share Link Ready (copy now)</div>
                  <div className="font-mono text-[11px] break-all bg-white p-2 rounded border border-blue-100 text-[#111827]">
                    {shareFullUrl}
                  </div>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="secondary" onClick={copyShareUrl}>
                      <Copy className="w-3.5 h-3.5" /> Copy Link
                    </Button>
                    <a
                      href={latestCreatedLink.sharePath}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs font-medium text-[#2563EB] hover:underline inline-flex items-center gap-1"
                    >
                      Open Portal <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>
              )}

              {shareLinks.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                    Share Link History ({shareLinks.length})
                  </div>
                  {shareLinks.map((lnk) => (
                    <div key={lnk.id} className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[#111827]">{lnk.tokenPreview}</span>
                        <span
                          className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${
                            lnk.isActive
                              ? 'bg-green-50 text-[#16A34A] border border-green-200'
                              : 'bg-slate-200 text-[#475569]'
                          }`}
                        >
                          {lnk.isRevoked ? 'Revoked' : lnk.isExpired ? 'Expired' : 'Active'}
                        </span>
                      </div>
                      <div className="text-[11px] text-[#64748B] flex flex-wrap items-center justify-between gap-2">
                        <span>Views: {lnk.accessCount} · Exp: {formatDate(lnk.expiresAt)}</span>
                        {lnk.isActive && canManageSensitive && (
                          <button
                            type="button"
                            onClick={() => revokeShareLinkMutation.mutate(lnk.id)}
                            disabled={revokeShareLinkMutation.isPending}
                            className="inline-flex items-center gap-1 text-[#DC2626] hover:underline cursor-pointer"
                          >
                            <ShieldOff className="w-3 h-3" /> Revoke
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>

      {/* Delete Draft Modal */}
      <Modal
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        title="Delete Draft Quotation"
        subtitle={`Are you sure you want to delete ${quo.quotationNumber}?`}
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
          This action permanently deletes the draft quotation.
        </p>
      </Modal>

      {/* Cancel Quotation Modal */}
      <Modal
        open={cancelOpen}
        onClose={() => setCancelOpen(false)}
        title={`Cancel ${quo.quotationNumber}`}
        subtitle="Cancelled quotations cannot be edited, accepted, or converted to invoices."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelOpen(false)}>Keep Quotation</Button>
            <Button
              variant="danger"
              disabled={transitionMutation.isPending}
              onClick={() => transitionMutation.mutate({ status: 'Cancelled', reason: cancelReason })}
            >
              {transitionMutation.isPending ? 'Cancelling...' : 'Confirm Cancellation'}
            </Button>
          </>
        }
      >
        <Field label="Cancellation Reason (Optional)">
          <Textarea
            rows={3}
            value={cancelReason}
            onChange={(e) => setCancelReason(e.target.value)}
            placeholder="e.g., Superseded by revised proposal or customer cancelled project..."
          />
        </Field>
      </Modal>

      <WhatsAppShareModal
        open={shareOpen}
        onClose={() => setShareOpen(false)}
        documentId={quo.id}
        documentNumber={quo.quotationNumber}
        kind="quotation"
        defaultPhone={quo.snapshot?.customer?.phone || ''}
      />
    </div>
  );
}
