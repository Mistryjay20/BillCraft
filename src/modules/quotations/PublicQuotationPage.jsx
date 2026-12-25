import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  CheckCircle2,
  XCircle,
  MessageSquarePlus,
  Download,
  FileText,
  AlertTriangle,
  Clock,
  ShieldCheck,
} from 'lucide-react';
import { publicApiRequest, downloadPublicQuotationPdf } from '../../services/api.js';
import { formatDate, formatINR } from '../../utils/formatters.js';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Textarea } from '../../components/ui/Input.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

export function PublicQuotationPage() {
  const { token } = useParams();
  const queryClient = useQueryClient();

  const [selectedAction, setSelectedAction] = useState('Accepted');
  const [responderName, setResponderName] = useState('');
  const [responderEmail, setResponderEmail] = useState('');
  const [comment, setComment] = useState('');
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  const { data, isLoading, error } = useQuery({
    queryKey: ['public-quotation', token],
    queryFn: () => publicApiRequest(`/public/quotations/${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: false,
  });

  const respondMutation = useMutation({
    mutationFn: (payload) =>
      publicApiRequest(`/public/quotations/${encodeURIComponent(token)}/respond`, {
        method: 'POST',
        body: payload,
      }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['public-quotation', token] });
      toast.success(`Response submitted (${res.response?.responseType || res.status})`);
    },
    onError: (err) => toast.error(err.message || 'Failed to submit response'),
  });

  const handleDownloadPdf = async () => {
    if (!token || downloadingPdf) return;
    setDownloadingPdf(true);
    try {
      await downloadPublicQuotationPdf(token, `${data?.quotationNumber || 'quotation'}.pdf`);
      toast.success('Downloaded quotation PDF');
    } catch (err) {
      toast.error(err.message || 'Failed to download PDF');
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleSubmitResponse = (e) => {
    e.preventDefault();
    if (!responderName.trim()) {
      toast.error('Please enter your name');
      return;
    }
    if (selectedAction === 'ChangesRequested' && !comment.trim()) {
      toast.error('Please describe the changes you would like');
      return;
    }
    respondMutation.mutate({
      responseType: selectedAction,
      responderName: responderName.trim(),
      responderEmail: responderEmail.trim() || null,
      comment: comment.trim() || null,
    });
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center p-6">
        <div className="text-sm text-[#64748B]">Loading shared quotation...</div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center p-6">
        <Card className="max-w-md w-full p-6 text-center space-y-3">
          <AlertTriangle className="w-10 h-10 text-[#D97706] mx-auto" />
          <h1 className="font-display text-lg font-semibold text-[#111827]">Quotation Link Unavailable</h1>
          <p className="text-sm text-[#64748B]">
            {error?.message || 'This quotation share link is invalid, expired, or has been revoked.'}
          </p>
        </Card>
      </div>
    );
  }

  const biz = data.business || {};
  const cust = data.customer || {};

  return (
    <div className="min-h-screen bg-[#F8FAFC] py-8 px-4">
      <div className="max-w-4xl mx-auto space-y-6">
        {/* Header Bar */}
        <Card className="p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-lg bg-[#EFF6FF] text-[#2563EB] flex items-center justify-center shrink-0">
              <FileText className="w-5 h-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="font-display text-lg font-bold text-[#111827]">
                  {biz.tradeName || biz.businessName || 'Commercial Quotation'}
                </h1>
                <span className="px-2 py-0.5 text-xs font-mono font-semibold bg-slate-100 text-[#111827] rounded border border-slate-200">
                  {data.quotationNumber}
                </span>
                <StatusLabel status={data.status} />
              </div>
              <p className="text-xs text-[#64748B] mt-1">
                Issued {formatDate(data.issueDate)} · Valid Until {formatDate(data.validUntil)}
                {data.paymentTerms ? ` · ${data.paymentTerms}` : ''}
              </p>
            </div>
          </div>
          {data.allowPdfDownload && (
            <Button variant="secondary" onClick={handleDownloadPdf} disabled={downloadingPdf}>
              <Download className="w-4 h-4" />
              {downloadingPdf ? 'Preparing PDF...' : 'Download PDF'}
            </Button>
          )}
        </Card>

        {/* Expiry or Status Banner */}
        {data.isQuotationExpired && (
          <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-3 text-sm text-[#92400E]">
            <Clock className="w-5 h-5 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Quotation Validity Expired</div>
              <p className="text-xs mt-0.5">
                This quotation expired on {formatDate(data.validUntil)}. Please contact the sender for a revised quotation.
              </p>
            </div>
          </div>
        )}

        {/* Parties & Summary */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Card className="p-5 space-y-1.5 text-xs text-[#475569]">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">From</div>
            <div className="text-sm font-semibold text-[#111827]">{biz.legalName || biz.businessName}</div>
            {biz.address && <div>{biz.address}</div>}
            {(biz.city || biz.state || biz.pincode) && (
              <div>{[biz.city, biz.state, biz.pincode].filter(Boolean).join(', ')}</div>
            )}
            {biz.gstin && <div className="font-mono">GSTIN: {biz.gstin}</div>}
            {(biz.phone || biz.email) && <div>{[biz.phone, biz.email].filter(Boolean).join(' · ')}</div>}
          </Card>

          <Card className="p-5 space-y-1.5 text-xs text-[#475569]">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">Prepared For</div>
            <div className="text-sm font-semibold text-[#111827]">{cust.customerName}</div>
            {cust.billingAddress && <div>{cust.billingAddress}</div>}
            {cust.state && <div>State: {cust.state}</div>}
            {cust.gstin && <div className="font-mono">GSTIN: {cust.gstin}</div>}
            <div>Place of Supply: {data.placeOfSupply}</div>
          </Card>
        </div>

        {/* Line Items Table */}
        <Card>
          <CardHeader title="Quoted Items & Pricing" subtitle={data.isGst ? 'GST Tax Estimate' : 'Non-GST Estimate'} />
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-xs text-[#64748B]">
                  <th className="py-2.5 px-4 font-medium">Item</th>
                  <th className="py-2.5 px-4 font-medium">HSN/SAC</th>
                  <th className="py-2.5 px-4 font-medium text-right">Qty</th>
                  <th className="py-2.5 px-4 font-medium text-right">Rate</th>
                  {data.isGst && <th className="py-2.5 px-4 font-medium text-right">GST %</th>}
                  <th className="py-2.5 px-4 font-medium text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data.items || []).map((item, idx) => (
                  <tr key={idx}>
                    <td className="py-3 px-4 font-medium text-[#111827]">{item.name}</td>
                    <td className="py-3 px-4 font-mono text-xs text-[#64748B]">{item.hsnSac || '—'}</td>
                    <td className="py-3 px-4 text-right font-mono tabular-nums">
                      {item.quantity} {item.unit}
                    </td>
                    <td className="py-3 px-4 text-right font-mono tabular-nums">{formatINR(item.unitPrice)}</td>
                    {data.isGst && (
                      <td className="py-3 px-4 text-right font-mono tabular-nums">{item.gstRate}%</td>
                    )}
                    <td className="py-3 px-4 text-right font-mono font-semibold tabular-nums">
                      {formatINR(item.lineTotal)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="p-5 border-t border-slate-100 flex flex-col sm:flex-row sm:items-end justify-between gap-4">
            <div className="text-xs text-[#64748B] space-y-1 max-w-md">
              {data.amountInWords && (
                <div>
                  <span className="font-semibold text-[#111827]">Amount in words: </span>
                  {data.amountInWords}
                </div>
              )}
              {data.termsAndConditions && (
                <div>
                  <span className="font-semibold text-[#111827]">Terms: </span>
                  {data.termsAndConditions}
                </div>
              )}
            </div>
            <div className="w-full sm:w-72 space-y-1.5 text-sm">
              <div className="flex justify-between text-[#475569]">
                <span>Subtotal</span>
                <span className="font-mono tabular-nums">{formatINR(data.subtotal)}</span>
              </div>
              {Number(data.discountTotal) > 0 && (
                <div className="flex justify-between text-[#475569]">
                  <span>Discount</span>
                  <span className="font-mono tabular-nums text-[#DC2626]">-{formatINR(data.discountTotal)}</span>
                </div>
              )}
              <div className="flex justify-between text-[#475569]">
                <span>Taxable Value</span>
                <span className="font-mono tabular-nums">{formatINR(data.taxableTotal)}</span>
              </div>
              {data.isGst && (
                <div className="flex justify-between text-xs text-[#64748B]">
                  <span>Total GST</span>
                  <span className="font-mono tabular-nums">{formatINR(data.taxTotal)}</span>
                </div>
              )}
              <div className="flex justify-between pt-2 border-t border-slate-200 font-bold text-base">
                <span>Grand Total</span>
                <span className="font-mono tabular-nums text-[#2563EB]">{formatINR(data.grandTotal)}</span>
              </div>
            </div>
          </div>
        </Card>

        {/* Customer Response Card */}
        <Card>
          <CardHeader
            title="Customer Response"
            subtitle={
              data.canRespond
                ? 'Confirm acceptance, request revisions, or decline this quotation.'
                : 'Response status for this quotation.'
            }
          />
          <div className="p-5">
            {data.latestResponse && !data.canRespond && (
              <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl space-y-1.5 text-sm">
                <div className="flex items-center gap-2 font-semibold text-[#111827]">
                  <ShieldCheck className="w-4 h-4 text-[#16A34A]" />
                  <span>Response Recorded: </span>
                  <StatusLabel status={data.latestResponse.responseType} />
                </div>
                <div className="text-xs text-[#475569]">
                  Submitted by <span className="font-medium text-[#111827]">{data.latestResponse.responderName}</span> on{' '}
                  {formatDate(data.latestResponse.respondedAt, 'dd MMM yyyy, HH:mm')}
                </div>
                {data.latestResponse.comment && (
                  <p className="text-xs text-[#475569] pt-1 italic">&ldquo;{data.latestResponse.comment}&rdquo;</p>
                )}
              </div>
            )}

            {!data.latestResponse && !data.canRespond && (
              <p className="text-sm text-[#64748B]">
                This quotation is currently <strong className="text-[#111827]">{data.status}</strong> and is not accepting new responses.
              </p>
            )}

            {data.canRespond && (
              <form onSubmit={handleSubmitResponse} className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setSelectedAction('Accepted')}
                    className={`p-3 rounded-xl border text-left flex items-center gap-2.5 cursor-pointer transition-colors ${
                      selectedAction === 'Accepted'
                        ? 'border-[#16A34A] bg-green-50 text-[#166534]'
                        : 'border-slate-200 hover:bg-slate-50 text-[#111827]'
                    }`}
                  >
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    <div>
                      <div className="text-xs font-semibold">Accept Quotation</div>
                      <div className="text-[11px] opacity-80">Approve price & terms</div>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedAction('ChangesRequested')}
                    className={`p-3 rounded-xl border text-left flex items-center gap-2.5 cursor-pointer transition-colors ${
                      selectedAction === 'ChangesRequested'
                        ? 'border-[#D97706] bg-amber-50 text-[#92400E]'
                        : 'border-slate-200 hover:bg-slate-50 text-[#111827]'
                    }`}
                  >
                    <MessageSquarePlus className="w-4 h-4 shrink-0" />
                    <div>
                      <div className="text-xs font-semibold">Request Changes</div>
                      <div className="text-[11px] opacity-80">Suggest revisions</div>
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedAction('Rejected')}
                    className={`p-3 rounded-xl border text-left flex items-center gap-2.5 cursor-pointer transition-colors ${
                      selectedAction === 'Rejected'
                        ? 'border-[#DC2626] bg-red-50 text-[#991B1B]'
                        : 'border-slate-200 hover:bg-slate-50 text-[#111827]'
                    }`}
                  >
                    <XCircle className="w-4 h-4 shrink-0" />
                    <div>
                      <div className="text-xs font-semibold">Decline / Reject</div>
                      <div className="text-[11px] opacity-80">Do not proceed</div>
                    </div>
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Field label="Your Full Name" required>
                    <Input
                      required
                      value={responderName}
                      onChange={(e) => setResponderName(e.target.value)}
                      placeholder="Your Name"
                    />
                  </Field>
                  <Field label="Email Address (Optional)">
                    <Input
                      type="email"
                      value={responderEmail}
                      onChange={(e) => setResponderEmail(e.target.value)}
                      placeholder="Email Address"
                    />
                  </Field>
                </div>

                <Field
                  label={selectedAction === 'ChangesRequested' ? 'Requested Changes' : 'Comments / Notes (Optional)'}
                  required={selectedAction === 'ChangesRequested'}
                >
                  <Textarea
                    rows={3}
                    required={selectedAction === 'ChangesRequested'}
                    value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder={
                      selectedAction === 'ChangesRequested'
                        ? 'Specify quantity, pricing, or validity adjustments needed...'
                        : 'Optional confirmation note...'
                    }
                  />
                </Field>

                <div className="flex justify-end">
                  <Button type="submit" disabled={respondMutation.isPending}>
                    {respondMutation.isPending ? 'Submitting...' : `Submit Response`}
                  </Button>
                </div>
              </form>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
