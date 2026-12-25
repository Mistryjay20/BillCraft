import { useState, useEffect, useRef } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  ArrowDown,
  Plus,
  Trash2,
  CheckCircle2,
  FileText,
  Download,
  Save,
  SkipForward,
  ExternalLink,
  ShieldAlert,
} from 'lucide-react';
import { apiRequest, downloadDocumentPdf } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { INDIAN_STATES, STANDARD_GST_RATES, formatINR } from '../../utils/formatters.js';
import {
  buildFormDefaultValues,
  hasCustomFormFields,
  isInteractiveFormField,
  reconcileFormValues,
  resolveBoundCustomValues,
} from '../../../shared/templateSchema.js';
import { DynamicFormRenderer, validateFormValues } from '../form-builder/DynamicFormRenderer.jsx';
import { DocumentPreviewRenderer } from '../../components/DocumentPreviewRenderer.jsx';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { SearchableSelect } from '../../components/ui/SearchableSelect.jsx';
import { cn } from '../../utils/cn.js';

const STEPS = [
  { id: 1, title: 'Customer & Template' },
  { id: 2, title: 'Custom Form Fields' },
  { id: 3, title: 'Products & Pricing' },
  { id: 4, title: 'Preview & Issue' },
];

const VALIDITY_TERM_OPTIONS = [
  { value: 'Net 7', label: 'Valid 7 Days', days: 7 },
  { value: 'Net 15', label: 'Valid 15 Days', days: 15 },
  { value: 'Net 30', label: 'Valid 30 Days', days: 30 },
  { value: 'Net 45', label: 'Valid 45 Days', days: 45 },
  { value: 'Net 60', label: 'Valid 60 Days', days: 60 },
  { value: 'Custom', label: 'Custom Valid Until', days: null },
];

function addDaysToIso(baseIso, days) {
  const base = baseIso ? new Date(`${baseIso}T00:00:00Z`) : new Date();
  if (Number.isNaN(base.getTime())) return new Date().toISOString().slice(0, 10);
  base.setUTCDate(base.getUTCDate() + Number(days || 0));
  return base.toISOString().slice(0, 10);
}

function inferValidityTerm(issueDate, validUntil, explicitTerm) {
  if (explicitTerm) return explicitTerm;
  if (!issueDate || !validUntil) return 'Net 15';
  const start = new Date(`${issueDate}T00:00:00Z`).getTime();
  const end = new Date(`${validUntil}T00:00:00Z`).getTime();
  if (Number.isNaN(start) || Number.isNaN(end)) return 'Custom';
  const diffDays = Math.round((end - start) / 86400000);
  const matched = VALIDITY_TERM_OPTIONS.find((opt) => opt.days !== null && opt.days === diffDays);
  return matched ? matched.value : 'Custom';
}

function createRequestKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `quo-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function CreateQuotationPage() {
  const navigate = useNavigate();
  const { id: routeDraftId } = useParams();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);

  const initialDraftId = routeDraftId || '';

  const [draftId, setDraftId] = useState(initialDraftId);
  const [quotationNumber, setQuotationNumber] = useState('');
  const [step, setStep] = useState(1);
  const [customerId, setCustomerId] = useState('');
  const [templateId, setTemplateId] = useState('');
  const [issueDate, setIssueDate] = useState(new Date().toISOString().slice(0, 10));
  const [paymentTerms, setPaymentTerms] = useState('Net 15');
  const [validUntil, setValidUntil] = useState(addDaysToIso(new Date().toISOString().slice(0, 10), 15));
  const [placeOfSupply, setPlaceOfSupply] = useState('Gujarat');
  const [isGst, setIsGst] = useState(true);
  const [documentDiscountAmount, setDocumentDiscountAmount] = useState(0);
  const [notes, setNotes] = useState('');
  const [bodyContent, setBodyContent] = useState('');

  const [customFields, setCustomFields] = useState({});
  const [formErrors, setFormErrors] = useState({});
  const [skippedStep2Banner, setSkippedStep2Banner] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isDownloadingPdf, setIsDownloadingPdf] = useState(false);

  const [items, setItems] = useState([
    { productId: '', name: '', code: '', hsnSac: '', unit: 'Nos', quantity: 1, unitPrice: 0, discountPercent: 0, gstRate: 18, taxInclusive: false },
  ]);
  const [taxPreview, setTaxPreview] = useState(null);

  const hydratedDraftIdRef = useRef('');
  const skipNextTemplateResetRef = useRef(false);
  const inFlightRef = useRef(false);
  const clientRequestIdRef = useRef(createRequestKey());

  const { data: custData } = useQuery({
    queryKey: ['customers-active', activeOrgId],
    queryFn: () => apiRequest('/customers'),
    enabled: Boolean(activeOrgId),
  });
  const { data: tplData } = useQuery({
    queryKey: ['templates-active', activeOrgId],
    queryFn: () => apiRequest('/templates?category=quotation'),
    enabled: Boolean(activeOrgId),
  });
  const { data: prodData } = useQuery({
    queryKey: ['products-active', activeOrgId],
    queryFn: () => apiRequest('/products'),
    enabled: Boolean(activeOrgId),
  });
  const { data: settingsData } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/settings`),
    enabled: Boolean(activeOrgId),
  });
  const { data: existingDraft } = useQuery({
    queryKey: ['quotation-draft-edit', initialDraftId],
    queryFn: () => apiRequest(`/quotations/${initialDraftId}`),
    enabled: Boolean(activeOrgId && initialDraftId),
  });

  const customers = (custData?.items || []).filter((c) => !c.isArchived || c.id === customerId);
  const allActiveTemplates = (tplData?.items || []).filter((t) => !t.isArchived || t.id === templateId);
  // Prioritize quotation templates at the top while still permitting invoice layouts if needed
  const templates = allActiveTemplates.filter((t) => t.category === 'quotation' || t.documentType === 'quotation');
  const products = (prodData?.items || []).filter((p) => !p.isArchived);

  const selectedCustomer = customers.find((c) => c.id === customerId);
  const selectedTemplate = templates.find((t) => t.id === templateId);
  const hasCustomFields = hasCustomFormFields(selectedTemplate?.formFields || []);

  // Hydrate existing Draft quotation when editing
  useEffect(() => {
    if (!existingDraft || hydratedDraftIdRef.current === existingDraft.id) return;
    if (existingDraft.status !== 'Draft' || existingDraft.convertedInvoiceId) {
      toast.error('Only un-converted Draft quotations can be edited.');
      navigate(`/quotations/${existingDraft.id}`, { replace: true });
      return;
    }
    hydratedDraftIdRef.current = existingDraft.id;
    skipNextTemplateResetRef.current = true;
    setDraftId(existingDraft.id);
    setQuotationNumber(existingDraft.quotationNumber || '');
    setCustomerId(existingDraft.customerId);
    setTemplateId(existingDraft.templateId);
    const hydratedIssue = existingDraft.issueDate || new Date().toISOString().slice(0, 10);
    const hydratedValid = existingDraft.validUntil || hydratedIssue;
    setIssueDate(hydratedIssue);
    setValidUntil(hydratedValid);
    setPaymentTerms(
      inferValidityTerm(
        hydratedIssue,
        hydratedValid,
        existingDraft.paymentTerms || existingDraft.snapshot?.meta?.paymentTerms
      )
    );
    setPlaceOfSupply(existingDraft.placeOfSupply || 'Gujarat');
    setIsGst(Boolean(existingDraft.isGst));
    setNotes(existingDraft.notes || existingDraft.snapshot?.meta?.termsAndConditions || '');
    setBodyContent(existingDraft.bodyContent || existingDraft.snapshot?.meta?.bodyContent || '');
    setDocumentDiscountAmount(Number(existingDraft.documentDiscountAmount ?? existingDraft.snapshot?.totals?.documentDiscountAmount ?? 0));
    setCustomFields(existingDraft.customFields || {});
    if (Array.isArray(existingDraft.snapshot?.items) && existingDraft.snapshot.items.length > 0) {
      setItems(
        existingDraft.snapshot.items.map((it) => ({
          productId: it.productId || '',
          name: it.name || '',
          code: it.code || '',
          hsnSac: it.hsnSac || '',
          unit: it.unit || 'Nos',
          quantity: Number(it.quantity || 1),
          unitPrice: Number(it.unitPrice || 0),
          discountPercent: Number(it.discountPercent || 0),
          gstRate: Number(it.gstRate || 0),
          taxInclusive: Boolean(it.taxInclusive),
        }))
      );
    }
  }, [existingDraft, navigate]);

  // Apply organization defaults on new quotation creation
  const appliedOrgDefaultsRef = useRef(false);
  useEffect(() => {
    if (initialDraftId || !settingsData || appliedOrgDefaultsRef.current) return;
    appliedOrgDefaultsRef.current = true;
    const days = Number(settingsData.settings?.defaultPaymentTermsDays ?? 15);
    const matchedTerm = VALIDITY_TERM_OPTIONS.find((opt) => opt.days === days);
    setPaymentTerms(matchedTerm ? matchedTerm.value : 'Custom');
    setValidUntil(addDaysToIso(issueDate, days));
    const defaultPos = settingsData.businessProfile?.defaultPlaceOfSupply || settingsData.businessProfile?.state;
    if (defaultPos) setPlaceOfSupply(defaultPos);
    if (settingsData.settings?.defaultDocumentNotes) {
      setNotes((prev) => prev || settingsData.settings.defaultDocumentNotes);
    }
  }, [settingsData, initialDraftId, issueDate]);

  useEffect(() => {
    if (initialDraftId) return;
    if (!customerId && customers.length > 0) {
      setCustomerId(customers[0].id);
      if (customers[0].state) setPlaceOfSupply(customers[0].state);
    }
  }, [customers, customerId, initialDraftId]);

  useEffect(() => {
    if (initialDraftId) return;
    if (!templateId && templates.length > 0) {
      const qTpl = templates.find((t) => t.documentType === 'quotation') || templates[0];
      setTemplateId(qTpl.id);
      const gstDefault = settingsData?.settings?.defaultGstEnabled ?? true;
      setIsGst(qTpl.documentType === 'non_gst_invoice' ? false : gstDefault);
    }
  }, [templates, templateId, initialDraftId, settingsData]);

  useEffect(() => {
    if (!selectedTemplate) return;
    setFormErrors({});
    if (skipNextTemplateResetRef.current) {
      skipNextTemplateResetRef.current = false;
      setCustomFields((prev) => buildFormDefaultValues(selectedTemplate.formFields || [], prev));
      return;
    }
    setIsGst(selectedTemplate.documentType !== 'non_gst_invoice');
    setCustomFields((prev) => reconcileFormValues(selectedTemplate.formFields || [], prev));
  }, [selectedTemplate?.id]);

  useEffect(() => {
    if (step === 2 && selectedTemplate && !hasCustomFields) {
      setSkippedStep2Banner(true);
      setStep(3);
    }
  }, [step, selectedTemplate, hasCustomFields]);

  useEffect(() => {
    if (initialDraftId) return;
    if (products.length > 0 && items.length === 1 && !items[0].name) {
      const p = products[0];
      setItems([
        {
          productId: p.id,
          name: p.productName,
          code: p.productCode,
          hsnSac: p.hsnSac,
          unit: p.unit,
          quantity: 1,
          unitPrice: p.price,
          discountPercent: 0,
          gstRate: p.gstRate,
          taxInclusive: Boolean(p.taxInclusive),
        },
      ]);
    }
  }, [products, initialDraftId]);

  useEffect(() => {
    const valid = items.filter((i) => i.name && Number(i.quantity) > 0);
    if (!activeOrgId || valid.length === 0) {
      setTaxPreview(null);
      return;
    }
    const timer = setTimeout(() => {
      apiRequest('/tax/calculate', {
        method: 'POST',
        body: {
          isGst,
          placeOfSupply,
          documentDiscountAmount: Number(documentDiscountAmount || 0),
          items: valid,
        },
      })
        .then(setTaxPreview)
        .catch(() => {});
    }, 180);
    return () => clearTimeout(timer);
  }, [items, isGst, placeOfSupply, documentDiscountAmount, activeOrgId]);

  const handleIssueDateChange = (nextDate) => {
    setIssueDate(nextDate);
    const termOpt = VALIDITY_TERM_OPTIONS.find((opt) => opt.value === paymentTerms);
    if (termOpt && termOpt.days !== null) {
      setValidUntil(addDaysToIso(nextDate, termOpt.days));
    }
  };

  const handleValidityTermsChange = (nextTerm) => {
    setPaymentTerms(nextTerm);
    const termOpt = VALIDITY_TERM_OPTIONS.find((opt) => opt.value === nextTerm);
    if (termOpt && termOpt.days !== null) {
      setValidUntil(addDaysToIso(issueDate, termOpt.days));
    }
  };

  const handleTemplateSelect = (nextTemplateId) => {
    setTemplateId(nextTemplateId);
    setSkippedStep2Banner(false);
    setFormErrors({});
    const nextTpl = templates.find((t) => t.id === nextTemplateId);
    if (nextTpl) {
      setIsGst(nextTpl.documentType !== 'non_gst_invoice');
      setCustomFields((prev) => reconcileFormValues(nextTpl.formFields || [], prev));
    }
  };

  const handleSelectProduct = (idx, prodId) => {
    const prod = products.find((p) => p.id === prodId);
    const next = [...items];
    if (prod) {
      next[idx] = {
        ...next[idx],
        productId: prod.id,
        name: prod.productName,
        code: prod.productCode,
        hsnSac: prod.hsnSac,
        unit: prod.unit,
        unitPrice: prod.price,
        gstRate: prod.gstRate,
        taxInclusive: Boolean(prod.taxInclusive),
      };
    } else {
      next[idx] = { ...next[idx], productId: '' };
    }
    setItems(next);
  };

  const handleMoveItem = (idx, direction) => {
    const targetIdx = idx + direction;
    if (targetIdx < 0 || targetIdx >= items.length) return;
    const next = [...items];
    const [moved] = next.splice(idx, 1);
    next.splice(targetIdx, 0, moved);
    setItems(next);
  };

  const persistQuotation = async ({ targetStatus = 'Draft', stayInWizard = false } = {}) => {
    if (!canEdit) {
      toast.error('Viewer role has read-only access and cannot create or modify quotations.');
      return null;
    }
    if (inFlightRef.current) return null;

    if (!customerId || !templateId) {
      toast.error('Select both a customer and a template first');
      return null;
    }
    const validItems = items.filter((i) => i.name && Number(i.quantity) > 0);
    if (validItems.length === 0 && !bodyContent.trim()) {
      toast.error('Add a product line item or quotation body content before saving');
      return null;
    }
    if (selectedTemplate && hasCustomFields) {
      const errs = validateFormValues(selectedTemplate.formFields || [], customFields);
      setFormErrors(errs);
      if (Object.keys(errs).length > 0) {
        toast.error('Please complete all required custom form fields');
        setStep(2);
        return null;
      }
    }

    inFlightRef.current = true;
    setIsSaving(true);
    try {
      const payload = {
        customerId,
        templateId,
        issueDate,
        validUntil,
        paymentTerms,
        placeOfSupply,
        isGst,
        documentDiscountAmount: Number(documentDiscountAmount || 0),
        customFields,
        items: validItems,
        bodyContent,
        notes,
      };

      let saved;
      if (draftId) {
        saved = await apiRequest(`/quotations/${draftId}`, {
          method: 'PUT',
          body: {
            ...payload,
            status: targetStatus,
          },
        });
      } else {
        saved = await apiRequest('/quotations', {
          method: 'POST',
          headers: { 'X-Idempotency-Key': clientRequestIdRef.current },
          body: {
            ...payload,
            status: targetStatus,
            clientRequestId: clientRequestIdRef.current,
          },
        });
      }

      setDraftId(saved.id);
      setQuotationNumber(saved.quotationNumber || '');
      queryClient.invalidateQueries({ queryKey: ['quotations'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['quotation-detail', saved.id] });

      if (!stayInWizard) {
        toast.success(
          saved.status === 'Sent'
            ? `Quotation ${saved.quotationNumber} issued!`
            : `Saved draft ${saved.quotationNumber}`
        );
        navigate(`/quotations/${saved.id}`);
      } else {
        toast.success(`Quotation draft saved (${saved.quotationNumber})`);
      }
      return saved;
    } catch (err) {
      toast.error(err.message);
      return null;
    } finally {
      inFlightRef.current = false;
      setIsSaving(false);
    }
  };

  const handleGenerateAndDownloadPdf = async () => {
    if (inFlightRef.current || isDownloadingPdf) return;
    setIsDownloadingPdf(true);
    try {
      const saved = await persistQuotation({ targetStatus: 'Draft', stayInWizard: true });
      if (!saved) return;
      await apiRequest(`/documents/${saved.id}/generate`, {
        method: 'POST',
        body: { kind: 'quotation' },
      });
      await downloadDocumentPdf(saved.id, 'quotation', `${saved.quotationNumber || 'quotation'}.pdf`);
      toast.success(`Generated PDF for ${saved.quotationNumber}`);
    } catch (err) {
      toast.error(err.message || 'Failed to generate PDF');
    } finally {
      setIsDownloadingPdf(false);
    }
  };

  const handleNextStep = () => {
    if (step === 1) {
      if (!customerId || !templateId) {
        toast.error('Select both a customer and a template');
        return;
      }
      if (!hasCustomFields) {
        setSkippedStep2Banner(true);
        setStep(3);
        return;
      }
      setSkippedStep2Banner(false);
      setStep(2);
      return;
    }
    if (step === 2 && selectedTemplate) {
      const errs = validateFormValues(selectedTemplate.formFields || [], customFields);
      setFormErrors(errs);
      if (Object.keys(errs).length > 0) {
        toast.error('Please complete all required custom form fields');
        return;
      }
      setStep(3);
      return;
    }
    if (step === 3) {
      const valid = items.filter((i) => i.name && Number(i.quantity) > 0);
      if (valid.length === 0 && !bodyContent.trim()) {
        toast.error('Add a product line item or quotation body content');
        return;
      }
      setStep(4);
    }
  };

  const handlePreviousStep = () => {
    if (step === 3 && !hasCustomFields) {
      setStep(1);
      return;
    }
    setStep((s) => Math.max(1, s - 1));
  };

  if (!canEdit) {
    return (
      <div className="max-w-xl mx-auto mt-10">
        <Card className="p-6 text-center space-y-3">
          <ShieldAlert className="w-8 h-8 text-[#D97706] mx-auto" />
          <h2 className="font-display text-lg font-semibold text-[#111827]">Read-Only Role</h2>
          <p className="text-sm text-[#64748B]">
            Your role ({activeRole}) does not allow creating or editing quotations.
          </p>
          <div className="pt-2">
            <Button variant="secondary" onClick={() => navigate('/quotations')}>
              <ArrowLeft className="w-4 h-4" /> Back to Quotations
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const resolvedCustomFields = resolveBoundCustomValues({
    formFields: selectedTemplate?.formFields || [],
    bindings: selectedTemplate?.bindings || [],
    values: customFields,
    contextData: {
      subtotal: taxPreview?.subtotal || 0,
      discount: taxPreview?.totalDiscount || 0,
      customers,
      products,
    },
  });

  const previewSnapshot = {
    business: settingsData?.businessProfile || {},
    customer: selectedCustomer
      ? {
          customerName: selectedCustomer.businessName || selectedCustomer.customerName,
          billingAddress: selectedCustomer.billingAddress,
          phone: selectedCustomer.phone,
          email: selectedCustomer.email,
          gstin: selectedCustomer.gstin,
          state: selectedCustomer.state,
        }
      : {},
    meta: {
      issueDate,
      validUntil,
      dueDate: validUntil,
      paymentTerms,
      placeOfSupply,
      paymentMode: resolvedCustomFields.payment_mode ?? '',
      referenceNumber: resolvedCustomFields.reference_number ?? '',
      termsAndConditions: notes || settingsData?.businessProfile?.defaultTerms,
      bodyContent,
    },
    customFields: resolvedCustomFields,
    items: taxPreview?.items || items,
    totals: taxPreview || {},
    isGst,
  };

  const bindingSummaryEntries = Object.entries(resolvedCustomFields).filter(
    ([key, val]) => !key.endsWith('_rows') && !key.endsWith('_ref') && val !== undefined && val !== null && String(val).trim() !== ''
  );

  const productOptions = [
    { value: '', label: 'Custom Item (Manual Entry)', sublabel: 'Enter custom description & rate' },
    ...products.map((p) => ({
      value: p.id,
      label: p.productName,
      sublabel: [p.productCode, p.hsnSac ? `HSN ${p.hsnSac}` : null, `GST ${p.gstRate}%`].filter(Boolean).join(' · '),
      badge: formatINR(p.price),
    })),
  ];

  return (
    <div className="space-y-6 max-w-[1300px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => navigate('/quotations')}
            className="p-2 text-slate-500 hover:text-[#111827] hover:bg-white border border-slate-200 rounded-lg cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h2 className="font-display text-xl font-semibold text-[#111827]">
                {draftId ? 'Edit Draft Quotation' : 'Create Quotation'}
              </h2>
              {quotationNumber && (
                <span className="px-2 py-0.5 text-xs font-mono font-medium bg-slate-100 text-[#475569] rounded border border-slate-200">
                  {quotationNumber}
                </span>
              )}
            </div>
            <p className="text-xs text-[#64748B]">
              Customer &amp; Template → Dynamic Custom Fields → Products &amp; Pricing → Preview &amp; Issue
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {draftId && (
            <Button variant="secondary" size="sm" onClick={() => navigate(`/quotations/${draftId}`)}>
              <ExternalLink className="w-3.5 h-3.5" /> View Quotation
            </Button>
          )}
          {step >= 2 && (
            <Button
              variant="secondary"
              size="sm"
              disabled={isSaving}
              onClick={() => persistQuotation({ targetStatus: 'Draft', stayInWizard: true })}
            >
              <Save className="w-3.5 h-3.5" />
              {draftId ? 'Update Draft' : 'Save Draft'}
            </Button>
          )}
        </div>
      </div>

      {/* Stepper */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {STEPS.map((s) => {
          const isStep2Skipped = s.id === 2 && selectedTemplate && !hasCustomFields;
          const isClickable = !isStep2Skipped && s.id < step;
          return (
            <button
              key={s.id}
              type="button"
              disabled={!isClickable && s.id !== step}
              onClick={() => {
                if (isClickable) setStep(s.id);
              }}
              className={cn(
                'px-4 py-3 rounded-xl border text-left transition-colors',
                isClickable ? 'cursor-pointer' : 'cursor-default',
                isStep2Skipped
                  ? 'bg-slate-50 border-slate-200 text-slate-400 opacity-75'
                  : step === s.id
                    ? 'bg-[#EFF6FF] border-[#2563EB] text-[#2563EB]'
                    : step > s.id
                      ? 'bg-white border-slate-200 text-[#16A34A]'
                      : 'bg-white border-slate-200 text-[#64748B]'
              )}
            >
              <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
                <span>Step {s.id}</span>
                {isStep2Skipped && (
                  <span className="inline-flex items-center gap-1 text-[10px] font-medium text-slate-500">
                    <SkipForward className="w-3 h-3" /> Skipped
                  </span>
                )}
              </div>
              <div className="text-sm font-semibold mt-0.5">{s.title}</div>
            </button>
          );
        })}
      </div>

      {/* Step 1: Customer & Template */}
      {step === 1 && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Card>
            <CardHeader title="1. Select Customer, Validity & Terms" />
            <div className="p-5 space-y-4">
              <Field label="Customer" required>
                <Select
                  value={customerId}
                  onChange={(e) => {
                    const id = e.target.value;
                    setCustomerId(id);
                    const c = customers.find((x) => x.id === id);
                    if (c?.state) setPlaceOfSupply(c.state);
                  }}
                >
                  <option value="">Choose customer...</option>
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.businessName || c.customerName} ({c.state})
                    </option>
                  ))}
                </Select>
              </Field>
              {selectedCustomer && (
                <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-xs text-[#475569] space-y-1">
                  <div className="font-semibold text-[#111827]">{selectedCustomer.businessName || selectedCustomer.customerName}</div>
                  <div>{selectedCustomer.billingAddress}</div>
                  <div className="font-mono">GSTIN: {selectedCustomer.gstin || 'Unregistered'} · {selectedCustomer.phone}</div>
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <Field label="Issue Date" required>
                  <Input type="date" value={issueDate} onChange={(e) => handleIssueDateChange(e.target.value)} />
                </Field>
                <Field label="Validity Term">
                  <Select value={paymentTerms} onChange={(e) => handleValidityTermsChange(e.target.value)}>
                    {VALIDITY_TERM_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Valid Until" required>
                  <Input
                    type="date"
                    value={validUntil}
                    onChange={(e) => {
                      setValidUntil(e.target.value);
                      setPaymentTerms('Custom');
                    }}
                  />
                </Field>
              </div>
              <Field label="Place of Supply (Determines CGST+SGST vs IGST)" required>
                <Select value={placeOfSupply} onChange={(e) => setPlaceOfSupply(e.target.value)}>
                  {INDIAN_STATES.map((st) => (
                    <option key={st} value={st}>{st}</option>
                  ))}
                </Select>
              </Field>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="2. Select Quotation Template"
              subtitle="Templates with custom fields open Step 2 automatically; others go straight to Products & Pricing."
            />
            <div className="p-5 space-y-3">
              {templates.map((t) => {
                const interactiveCount = (t.formFields || []).filter(isInteractiveFormField).length;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => handleTemplateSelect(t.id)}
                    className={cn(
                      'w-full p-3.5 rounded-xl border text-left flex items-center justify-between gap-3 cursor-pointer transition-colors',
                      templateId === t.id ? 'border-[#2563EB] bg-[#EFF6FF]/60' : 'border-slate-200 hover:bg-slate-50'
                    )}
                  >
                    <div>
                      <div className="text-sm font-semibold text-[#111827]">{t.name}</div>
                      <div className="text-xs text-[#64748B] mt-0.5">
                        {t.paperSize} · {interactiveCount > 0 ? `${interactiveCount} custom form field${interactiveCount === 1 ? '' : 's'}` : 'No custom fields (skips Step 2)'} · v{t.currentVersion}
                      </div>
                    </div>
                    <FileText className={cn('w-4 h-4 shrink-0', templateId === t.id ? 'text-[#2563EB]' : 'text-slate-400')} />
                  </button>
                );
              })}
              <label className="inline-flex items-center gap-2 text-xs font-medium text-[#111827] pt-2 cursor-pointer">
                <input type="checkbox" checked={isGst} onChange={(e) => setIsGst(e.target.checked)} />
                Enable GST Tax Calculation (CGST/SGST/IGST)
              </label>
            </div>
          </Card>
        </div>
      )}

      {/* Step 2: Custom Form Fields */}
      {step === 2 && hasCustomFields && (
        <Card>
          <CardHeader
            title={`Custom Form Fields · ${selectedTemplate?.name || ''}`}
            subtitle="Fields below are generated dynamically from the selected template and automatically bind to document {{variables}}."
          />
          <div className="p-6">
            <DynamicFormRenderer
              formFields={selectedTemplate?.formFields || []}
              values={customFields}
              onChange={(nextValues) => {
                setCustomFields(nextValues);
                if (Object.keys(formErrors).length > 0) {
                  setFormErrors(validateFormValues(selectedTemplate?.formFields || [], nextValues));
                }
              }}
              errors={formErrors}
              contextData={{
                subtotal: taxPreview?.subtotal || 0,
                discount: taxPreview?.totalDiscount || 0,
                customers,
                products,
              }}
            />
          </div>
        </Card>
      )}

      {/* Step 3: Products & Pricing */}
      {step === 3 && (
        <div className="space-y-4">
          {skippedStep2Banner && !hasCustomFields && (
            <div className="px-4 py-2.5 bg-slate-50 border border-slate-200 rounded-xl text-xs text-[#475569] flex items-center gap-2">
              <SkipForward className="w-4 h-4 text-[#2563EB] shrink-0" />
              <span>
                Step 2 (Custom Form Fields) was automatically skipped because{' '}
                <strong className="text-[#111827]">{selectedTemplate?.name}</strong> has no custom input fields.
              </span>
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="lg:col-span-8">
              <CardHeader
                title="Quoted Products & Services"
                action={
                  <div className="flex items-center gap-3">
                    <label className="inline-flex items-center gap-1.5 text-xs font-medium text-[#475569] cursor-pointer">
                      <input type="checkbox" checked={isGst} onChange={(e) => setIsGst(e.target.checked)} />
                      GST Enabled
                    </label>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        setItems([
                          ...items,
                          {
                            productId: '',
                            name: '',
                            code: '',
                            hsnSac: '',
                            unit: 'Nos',
                            quantity: 1,
                            unitPrice: 0,
                            discountPercent: 0,
                            gstRate: Number(settingsData?.settings?.defaultGstRate ?? 18),
                            taxInclusive: Boolean(settingsData?.settings?.taxInclusiveDefault),
                          },
                        ])
                      }
                    >
                      <Plus className="w-3.5 h-3.5" /> Add Line Item
                    </Button>
                  </div>
                }
              />
              <div className="p-4 space-y-3">
                {items.map((row, idx) => (
                  <div key={idx} className="p-3 border border-slate-200 rounded-xl space-y-3 bg-slate-50/40">
                    <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
                      <div className="sm:col-span-5">
                        <Field label="Catalog Product / Service">
                          <SearchableSelect
                            compact
                            value={row.productId}
                            onChange={(val) => handleSelectProduct(idx, val)}
                            options={productOptions}
                            placeholder="Search product or enter custom..."
                            searchPlaceholder="Search by name, SKU, or HSN..."
                          />
                        </Field>
                      </div>
                      <div className="sm:col-span-5">
                        <Field label="Item Description" required>
                          <Input
                            value={row.name}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], name: e.target.value };
                              setItems(next);
                            }}
                            placeholder="Quoted product or service..."
                            className="h-8 text-xs"
                          />
                        </Field>
                      </div>
                      <div className="sm:col-span-2">
                        <Field label="HSN/SAC">
                          <Input
                            value={row.hsnSac}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], hsnSac: e.target.value };
                              setItems(next);
                            }}
                            className="h-8 text-xs font-mono"
                          />
                        </Field>
                      </div>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-12 gap-2.5 items-end">
                      <div className="sm:col-span-2">
                        <Field label="Qty">
                          <Input
                            type="number"
                            min="1"
                            step="1"
                            value={row.quantity}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], quantity: Number(e.target.value) };
                              setItems(next);
                            }}
                            className="h-8 text-xs font-mono tabular-nums"
                          />
                        </Field>
                      </div>
                      <div className="sm:col-span-2">
                        <Field label="Rate (INR)">
                          <Input
                            type="number"
                            min="0"
                            step="0.01"
                            value={row.unitPrice}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], unitPrice: Number(e.target.value) };
                              setItems(next);
                            }}
                            className="h-8 text-xs font-mono tabular-nums"
                          />
                        </Field>
                      </div>
                      <div className="sm:col-span-2">
                        <Field label="Disc %">
                          <Input
                            type="number"
                            min="0"
                            max="100"
                            value={row.discountPercent}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], discountPercent: Number(e.target.value) };
                              setItems(next);
                            }}
                            className="h-8 text-xs font-mono tabular-nums"
                          />
                        </Field>
                      </div>
                      <div className="sm:col-span-2">
                        <Field label="GST %">
                          <Select
                            disabled={!isGst}
                            value={row.gstRate}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], gstRate: Number(e.target.value) };
                              setItems(next);
                            }}
                            className="h-8 text-xs font-mono"
                          >
                            {STANDARD_GST_RATES.map((rate) => (
                              <option key={rate} value={rate}>{rate}%</option>
                            ))}
                          </Select>
                        </Field>
                      </div>
                      <div className="sm:col-span-2 flex items-center h-8">
                        <label className="inline-flex items-center gap-1.5 text-[11px] text-[#475569] cursor-pointer">
                          <input
                            type="checkbox"
                            disabled={!isGst}
                            checked={row.taxInclusive}
                            onChange={(e) => {
                              const next = [...items];
                              next[idx] = { ...next[idx], taxInclusive: e.target.checked };
                              setItems(next);
                            }}
                          />
                          Incl. Tax
                        </label>
                      </div>
                      <div className="sm:col-span-2 flex items-center justify-end gap-1 h-8">
                        <button
                          type="button"
                          disabled={idx === 0}
                          onClick={() => handleMoveItem(idx, -1)}
                          title="Move Up"
                          className="p-1 text-slate-400 hover:text-[#111827] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={idx === items.length - 1}
                          onClick={() => handleMoveItem(idx, 1)}
                          title="Move Down"
                          className="p-1 text-slate-400 hover:text-[#111827] disabled:opacity-30 cursor-pointer"
                        >
                          <ArrowDown className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setItems(items.filter((_, i) => i !== idx))}
                          title="Remove Line Item"
                          className="p-1 text-slate-400 hover:text-[#DC2626] disabled:opacity-30 cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                ))}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
                  <Field label="Additional Flat Discount (INR)">
                    <Input
                      type="number"
                      min="0"
                      step="0.01"
                      value={documentDiscountAmount}
                      onChange={(e) => setDocumentDiscountAmount(e.target.value)}
                      className="font-mono tabular-nums"
                    />
                  </Field>
                  <Field label="Quotation Notes / Terms">
                    <Textarea rows={1} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Optional validity or commercial terms..." />
                  </Field>
                </div>
                <Field label="Quotation Body Content">
                  <Textarea
                    rows={7}
                    maxLength={20000}
                    value={bodyContent}
                    onChange={(e) => setBodyContent(e.target.value)}
                    placeholder={'# Project Scope\nWebsite development and deployment\n- Responsive design\n- 3 months of support'}
                  />
                  <p className="mt-1 text-xs text-[#64748B]">Use # for a heading and - for bullet points. In the Template Designer, place and style a Paragraph/Text element bound to “Quotation Body Content”. You can use this with or without item rows.</p>
                </Field>
              </div>
            </Card>

            <Card className="lg:col-span-4 h-fit">
              <CardHeader
                title="Pricing & Tax Summary"
                subtitle={`Supply: ${taxPreview?.supplyType === 'inter_state' ? 'Inter-State (IGST)' : taxPreview?.supplyType === 'non_gst' ? 'Non-GST' : 'Intra-State (CGST + SGST)'}`}
              />
              <div className="p-5 space-y-2.5 text-sm">
                <div className="flex justify-between text-[#475569]">
                  <span>Subtotal</span>
                  <span className="font-mono tabular-nums">{formatINR(taxPreview?.subtotal || 0)}</span>
                </div>
                <div className="flex justify-between text-[#475569]">
                  <span>Discount</span>
                  <span className="font-mono tabular-nums text-[#DC2626]">-{formatINR(taxPreview?.totalDiscount || 0)}</span>
                </div>
                <div className="flex justify-between text-[#475569]">
                  <span>Taxable Value</span>
                  <span className="font-mono tabular-nums">{formatINR(taxPreview?.taxableTotal || 0)}</span>
                </div>
                {isGst && (
                  <>
                    <div className="flex justify-between text-[#475569]">
                      <span>CGST</span>
                      <span className="font-mono tabular-nums">{formatINR(taxPreview?.cgstTotal || 0)}</span>
                    </div>
                    <div className="flex justify-between text-[#475569]">
                      <span>SGST</span>
                      <span className="font-mono tabular-nums">{formatINR(taxPreview?.sgstTotal || 0)}</span>
                    </div>
                    <div className="flex justify-between text-[#475569]">
                      <span>IGST</span>
                      <span className="font-mono tabular-nums">{formatINR(taxPreview?.igstTotal || 0)}</span>
                    </div>
                  </>
                )}
                <div className="flex justify-between text-xs text-[#64748B]">
                  <span>Round Off</span>
                  <span className="font-mono tabular-nums">{formatINR(taxPreview?.roundOff || 0)}</span>
                </div>
                <div className="pt-3 border-t border-slate-200 flex justify-between font-display text-lg font-bold text-[#111827]">
                  <span>Grand Total</span>
                  <span className="font-mono tabular-nums text-[#2563EB]">{formatINR(taxPreview?.grandTotal || 0)}</span>
                </div>
                <div className="pt-1 text-xs text-[#64748B]">{taxPreview?.amountInWords || ''}</div>
              </div>
            </Card>
          </div>
        </div>
      )}

      {/* Step 4: Live Preview & Issue */}
      {step === 4 && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-8 bg-slate-100 border border-slate-200 rounded-xl p-6 overflow-auto max-h-[75vh]">
            {selectedTemplate && (
              <DocumentPreviewRenderer
                template={selectedTemplate}
                snapshot={previewSnapshot}
                documentNumber={quotationNumber || 'QUO-2026-PREVIEW'}
                zoom={0.78}
              />
            )}
          </div>
          <div className="lg:col-span-4 space-y-4">
            <Card className="h-fit">
              <CardHeader title="Finalize & Issue Quotation" subtitle="Save as Draft for revisions or Issue directly to your customer." />
              <div className="p-5 space-y-4">
                <div className="text-xs space-y-1.5 text-[#475569]">
                  <div>Customer: <strong className="text-[#111827]">{selectedCustomer?.businessName || selectedCustomer?.customerName}</strong></div>
                  <div>Template: <strong className="text-[#111827]">{selectedTemplate?.name}</strong></div>
                  <div>Validity: <strong className="text-[#111827]">{paymentTerms}</strong> · Until <strong className="text-[#111827]">{validUntil}</strong></div>
                  <div>Grand Total: <strong className="text-[#2563EB] font-mono tabular-nums">{formatINR(taxPreview?.grandTotal || 0)}</strong></div>
                </div>
                <div className="space-y-2.5 pt-2">
                  <Button
                    className="w-full justify-center"
                    disabled={isSaving || isDownloadingPdf}
                    onClick={() => persistQuotation({ targetStatus: 'Sent', stayInWizard: false })}
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    Issue Quotation (Sent)
                  </Button>
                  <Button
                    variant="secondary"
                    className="w-full justify-center"
                    disabled={isSaving || isDownloadingPdf}
                    onClick={() => persistQuotation({ targetStatus: 'Draft', stayInWizard: false })}
                  >
                    <Save className="w-4 h-4" />
                    {draftId ? 'Update Draft & Exit' : 'Save as Draft'}
                  </Button>
                  <Button
                    variant="secondary"
                    className="w-full justify-center"
                    disabled={isSaving || isDownloadingPdf}
                    onClick={handleGenerateAndDownloadPdf}
                  >
                    <Download className="w-4 h-4" />
                    {isDownloadingPdf ? 'Generating PDF...' : 'Generate & Download PDF'}
                  </Button>
                  {draftId && (
                    <Button
                      variant="secondary"
                      className="w-full justify-center"
                      onClick={() => navigate(`/quotations/${draftId}`)}
                    >
                      <ExternalLink className="w-4 h-4" />
                      View Quotation Detail
                    </Button>
                  )}
                </div>
              </div>
            </Card>

            {bindingSummaryEntries.length > 0 && (
              <Card>
                <CardHeader title="Bound Custom Values" subtitle="Dynamic {{variables}} resolved into the document" />
                <div className="p-4 space-y-2">
                  {bindingSummaryEntries.map(([key, val]) => (
                    <div key={key} className="flex items-start justify-between gap-2 text-xs border-b border-slate-100 pb-1.5 last:border-b-0 last:pb-0">
                      <span className="font-mono text-[#2563EB] shrink-0">{`{{${key}}}`}</span>
                      <span className="text-[#111827] font-medium text-right break-words">{String(val)}</span>
                    </div>
                  ))}
                </div>
              </Card>
            )}
          </div>
        </div>
      )}

      {/* Wizard Navigation Footer */}
      <div className="flex items-center justify-between pt-2">
        <Button variant="secondary" disabled={step === 1} onClick={handlePreviousStep}>
          <ArrowLeft className="w-4 h-4" /> Previous
        </Button>
        {step < 4 && (
          <Button onClick={handleNextStep}>
            Next Step <ArrowRight className="w-4 h-4" />
          </Button>
        )}
      </div>
    </div>
  );
}
