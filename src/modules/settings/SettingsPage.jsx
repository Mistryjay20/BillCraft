import { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Save, Building2, Plus, Upload, X, ShieldAlert, ReceiptIndianRupee, BookOpen } from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import {
  BUSINESS_TYPES,
  CURRENCIES,
  INDIAN_STATE_CATALOG,
  INDIAN_STATES,
  PAYMENT_TERMS_OPTIONS,
  STANDARD_GST_RATES,
  formatDate,
  getStateCode,
  isValidGstin,
  isValidPan,
  isValidPincode,
  stripStateCodeSuffix,
} from '../../utils/formatters.js';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

function formatPreviewNumber(settings, kind) {
  const invoice = kind === 'invoice';
  const prefix = String(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}Prefix`] || (invoice ? 'INV' : 'QUO')).trim();
  const suffix = String(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}Suffix`] || '');
  const start = Math.max(1, Number(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}StartNumber`] || 1));
  const padding = Math.min(12, Math.max(1, Number(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}Padding`] || 4)));
  const serverNext = Number(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}NextSequence`] || start);
  const sequence = Math.max(start, serverNext);
  const pattern = String(settings[`${kind === 'invoice' ? 'invoice' : 'quotation'}NumberPattern`] || '').trim();
  const now = new Date();
  const dateTokens = {
    YYYY: String(now.getFullYear()).padStart(4, '0'),
    YY: String(now.getFullYear()).slice(-2),
    MM: String(now.getMonth() + 1).padStart(2, '0'),
    DD: String(now.getDate()).padStart(2, '0'),
  };
  if (pattern) {
    let valid = true;
    let hasSequence = false;
    const rendered = pattern.replace(/\{([^{}]*)\}/g, (_match, token) => {
      if (token === 'PREFIX') return prefix;
      if (token === 'SUFFIX') return suffix;
      if (token in dateTokens) return dateTokens[token];
      if (token === 'SEQ') {
        hasSequence = true;
        return String(sequence).padStart(padding, '0');
      }
      if (/^#{1,12}$/.test(token)) {
        hasSequence = true;
        return String(sequence).padStart(token.length, '0');
      }
      valid = false;
      return '';
    });
    if (!valid || !hasSequence || /[{}]/.test(rendered) || rendered.length > 64 || !rendered) return 'Invalid pattern';
    return rendered;
  }
  const year = String(settings.fiscalYearLabel || '2026').trim() || '2026';
  return `${prefix || (invoice ? 'INV' : 'QUO')}-${year}-${String(sequence).padStart(padding, '0')}`;
}

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { activeOrgId, organizations, setOrganizations, setActiveOrgId } = useAuthStore();
  const currentOrgRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Owner';
  const canEdit = currentOrgRole === 'Owner' || currentOrgRole === 'Admin';

  const [profile, setProfile] = useState({});
  const [settings, setSettings] = useState({});
  const [errors, setErrors] = useState({});
  const [newOrgOpen, setNewOrgOpen] = useState(false);
  const [newOrgName, setNewOrgName] = useState('');
  const [newOrgState, setNewOrgState] = useState('Gujarat');
  const [newOrgGstin, setNewOrgGstin] = useState('');
  const [stateCodesOpen, setStateCodesOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/settings`),
    enabled: Boolean(activeOrgId),
  });

  const { data: taxConfig } = useQuery({
    queryKey: ['tax-config', activeOrgId],
    queryFn: () => apiRequest('/tax/config'),
    enabled: Boolean(activeOrgId),
  });

  useEffect(() => {
    if (data?.businessProfile) {
      setProfile({
        ...data.businessProfile,
        state: stripStateCodeSuffix(data.businessProfile.state) || 'Gujarat',
        stateCode: data.businessProfile.stateCode || getStateCode(data.businessProfile.state) || '24',
      });
    }
    if (data?.settings) {
      setSettings(data.settings);
    }
    setErrors({});
  }, [data]);

  const handleImageFileSelect = (fieldKey, label) => async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const isLogo = fieldKey === 'logoUrl';
    const allowedTypes = new Set(['image/png', 'image/jpeg', 'image/webp']);
    if (!allowedTypes.has(file.type)) {
      toast.error(`${label} must be a PNG, JPEG, or WebP image.`);
      return;
    }
    const maximumBytes = isLogo ? 20 * 1024 * 1024 : 1_400_000;
    if (file.size > maximumBytes) {
      toast.error(`${label} file is too large (maximum ${isLogo ? '20' : '1.4'} MB).`);
      return;
    }
    if (isLogo) {
      const formData = new FormData();
      formData.append('file', file, file.name);
      try {
        const stored = await apiRequest('/files/upload?purpose=organization_logo', { method: 'POST', body: formData });
        setProfile((prev) => ({ ...prev, logoUrl: stored.url }));
        toast.success('Logo uploaded. Save changes to apply it to this organization.');
      } catch (err) {
        toast.error(err.message || 'Logo upload failed.');
      } finally {
        e.target.value = '';
      }
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        setProfile((prev) => ({ ...prev, [fieldKey]: reader.result }));
      }
    };
    reader.readAsDataURL(file);
    e.target.value = '';
  };

  const validateBeforeSave = () => {
    const nextErrs = {};
    const legal = (profile.legalName || profile.businessName || '').trim();
    const trade = (profile.tradeName || profile.businessName || '').trim();
    if (!legal && !trade) {
      nextErrs.legalName = 'Legal or trade business name is required.';
    }
    if (!settings.organizationName || String(settings.organizationName).trim().length < 2) {
      nextErrs.organizationName = 'Organization name must be at least 2 characters.';
    }
    const stCode = profile.stateCode || getStateCode(profile.state);
    const cleanGstin = (profile.gstin || '').trim().toUpperCase();
    const cleanPan = (profile.pan || '').trim().toUpperCase();
    if (cleanGstin) {
      if (!isValidGstin(cleanGstin)) {
        nextErrs.gstin = 'Must match 15-char Indian GSTIN format (e.g. 24AABCS1429B1Z5).';
      } else if (stCode && cleanGstin.slice(0, 2) !== stCode) {
        nextErrs.gstin = `GSTIN prefix (${cleanGstin.slice(0, 2)}) must match ${profile.state} code (${stCode}).`;
      }
    }
    if (cleanPan) {
      if (!isValidPan(cleanPan)) {
        nextErrs.pan = 'Must match 10-char Indian PAN format (e.g. AABCS1429B).';
      } else if (cleanGstin && cleanGstin.length === 15 && cleanGstin.slice(2, 12) !== cleanPan) {
        nextErrs.pan = `PAN must match characters 3–12 of GSTIN (${cleanGstin.slice(2, 12)}).`;
      }
    }
    if (profile.pincode && !isValidPincode(profile.pincode)) {
      nextErrs.pincode = 'PIN code must be 6 digits and not start with 0.';
    }
    if (!(settings.invoicePrefix || '').trim()) {
      nextErrs.invoicePrefix = 'Required';
    }
    if (!(settings.quotationPrefix || '').trim()) {
      nextErrs.quotationPrefix = 'Required';
    }
    setErrors(nextErrs);
    return Object.keys(nextErrs).length === 0;
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      const displayName = (profile.tradeName || profile.businessName || profile.legalName || '').trim();
      const profilePayload = {
        ...profile,
        businessName: displayName,
        legalName: (profile.legalName || displayName).trim(),
        tradeName: (profile.tradeName || displayName).trim(),
        gstin: (profile.gstin || '').trim().toUpperCase(),
        pan: (profile.pan || '').trim().toUpperCase(),
      };
      const settingsPayload = {
        organizationName: (settings.organizationName || '').trim(),
        currency: settings.currency || 'INR',
        invoicePrefix: (settings.invoicePrefix || 'INV').trim().toUpperCase(),
        invoiceSuffix: (settings.invoiceSuffix || '').trim(),
        invoiceNumberPattern: (settings.invoiceNumberPattern || '').trim(),
        invoiceStartNumber: Math.max(1, Number(settings.invoiceStartNumber || 1)),
        invoicePadding: Math.min(12, Math.max(1, Number(settings.invoicePadding || 4))),
        quotationPrefix: (settings.quotationPrefix || 'QUO').trim().toUpperCase(),
        quotationSuffix: (settings.quotationSuffix || '').trim(),
        quotationNumberPattern: (settings.quotationNumberPattern || '').trim(),
        quotationStartNumber: Math.max(1, Number(settings.quotationStartNumber || 1)),
        quotationPadding: Math.min(12, Math.max(1, Number(settings.quotationPadding || 4))),
        fiscalYearLabel: (settings.fiscalYearLabel || '2026').trim(),
        defaultPaymentTerms: settings.defaultPaymentTerms || 'Net 15',
        defaultPaymentTermsDays: Math.max(0, Number(settings.defaultPaymentTermsDays ?? 15)),
        defaultGstEnabled: Boolean(settings.defaultGstEnabled ?? true),
        defaultGstRate: Number(settings.defaultGstRate ?? 18),
        taxInclusiveDefault: Boolean(settings.taxInclusiveDefault),
        roundOffEnabled: Boolean(settings.roundOffEnabled),
        whatsappCountryCode: (settings.whatsappCountryCode || '91').trim(),
        defaultDocumentNotes: settings.defaultDocumentNotes || '',
        showBankDetails: Boolean(settings.showBankDetails ?? true),
        showUpiQr: Boolean(settings.showUpiQr ?? true),
        showSignature: Boolean(settings.showSignature ?? true),
      };
      return apiRequest(`/organizations/${activeOrgId}/settings`, {
        method: 'PUT',
        body: { businessProfile: profilePayload, settings: settingsPayload },
      });
    },
    onSuccess: async () => {
      queryClient.invalidateQueries({ queryKey: ['org-settings', activeOrgId] });
      queryClient.invalidateQueries({ queryKey: ['tax-config', activeOrgId] });
      try {
        const orgsRes = await apiRequest('/organizations');
        if (orgsRes?.items) setOrganizations(orgsRes.items);
      } catch {
        // ignore header sync error
      }
      toast.success('Business profile, organization & tax settings saved');
    },
    onError: (err) => toast.error(err.message),
  });

  const createOrgMutation = useMutation({
    mutationFn: () =>
      apiRequest('/organizations', {
        method: 'POST',
        body: { name: newOrgName, state: newOrgState, gstin: newOrgGstin.trim().toUpperCase() },
      }),
    onSuccess: async (created) => {
      const orgsRes = await apiRequest('/organizations');
      setOrganizations(orgsRes.items);
      setActiveOrgId(created.id);
      setNewOrgOpen(false);
      setNewOrgName('');
      setNewOrgGstin('');
      queryClient.invalidateQueries();
      toast.success(`Switched to new organization "${created.name}"`);
    },
    onError: (err) => toast.error(err.message),
  });

  const handleSaveSubmit = (e) => {
    e.preventDefault();
    if (!canEdit) return;
    if (!validateBeforeSave()) {
      toast.error('Please fix the highlighted validation errors before saving.');
      return;
    }
    saveMutation.mutate();
  };

  if (isLoading) {
    return (
      <div className="space-y-6 max-w-[1200px] mx-auto animate-pulse">
        <div className="h-12 bg-slate-100 rounded-xl w-1/3" />
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 h-96 bg-slate-100 rounded-xl" />
          <div className="lg:col-span-5 h-96 bg-slate-100 rounded-xl" />
        </div>
      </div>
    );
  }

  const invoiceSample = formatPreviewNumber(settings, 'invoice');
  const quotationSample = formatPreviewNumber(settings, 'quotation');
  const standardSlabs = taxConfig?.standardRates || STANDARD_GST_RATES;
  const stateCatalog = taxConfig?.states || INDIAN_STATE_CATALOG;

  return (
    <form onSubmit={handleSaveSubmit} className="space-y-6 max-w-[1240px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Business &amp; Organization Settings</h2>
          <p className="text-sm text-[#64748B]">
            Configure legal identity, Indian GST credentials, document numbering, and tax defaults.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" variant="secondary" onClick={() => setStateCodesOpen(true)}>
            <BookOpen className="w-4 h-4" /> GST State Codes
          </Button>
          <Button type="button" variant="secondary" onClick={() => setNewOrgOpen(true)}>
            <Plus className="w-4 h-4" /> New Organization
          </Button>
          <Button type="submit" disabled={!canEdit || saveMutation.isPending}>
            <Save className="w-4 h-4" /> {saveMutation.isPending ? 'Saving...' : 'Save Changes'}
          </Button>
        </div>
      </div>

      {!canEdit && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 flex items-center gap-2.5">
          <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" />
          <span>
            You have <strong>{currentOrgRole}</strong> access in this workspace. Only <strong>Owner</strong> or{' '}
            <strong>Admin</strong> members can modify business profile and organization settings.
          </span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Business Profile */}
        <Card className="lg:col-span-7">
          <CardHeader
            title="Business Profile"
            subtitle="Bound into {{business_*}} and {{authorized_signatory_*}} document tokens."
          />
          <div className="p-5 space-y-5">
            {/* Logo & Branding Row */}
            <div className="flex flex-wrap items-center gap-4 p-3.5 bg-slate-50 border border-slate-200 rounded-xl">
              <div className="w-16 h-16 rounded-lg bg-white border border-slate-200 flex items-center justify-center overflow-hidden shrink-0">
                {profile.logoUrl ? (
                  <img src={profile.logoUrl} alt="Business logo" className="w-full h-full object-contain" />
                ) : (
                  <Building2 className="w-6 h-6 text-slate-300" />
                )}
              </div>
              <div className="flex-1 min-w-[200px] space-y-1.5">
                <div className="text-xs font-semibold text-[#111827]">Business Logo</div>
                <div className="flex flex-wrap items-center gap-2">
                  <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-[#111827] cursor-pointer">
                    <Upload className="w-3.5 h-3.5" /> Upload Logo
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      disabled={!canEdit}
                      onChange={handleImageFileSelect('logoUrl', 'Business logo')}
                      className="hidden"
                    />
                  </label>
                  {profile.logoUrl && canEdit && (
                    <button
                      type="button"
                      onClick={() => setProfile({ ...profile, logoUrl: '' })}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs text-slate-500 hover:text-[#DC2626] cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" /> Remove
                    </button>
                  )}
                </div>
                <Input
                  disabled={!canEdit}
                  value={profile.logoUrl?.startsWith('data:') ? '' : profile.logoUrl || ''}
                  onChange={(e) => setProfile({ ...profile, logoUrl: e.target.value })}
                  placeholder={profile.logoUrl?.startsWith('data:') ? 'Uploaded image stored' : 'Or paste image URL (https://...)'}
                  className="h-8 text-xs"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field label="Legal Business Name" required error={errors.legalName}>
                <Input
                  disabled={!canEdit}
                  value={profile.legalName ?? profile.businessName ?? ''}
                  onChange={(e) => setProfile({ ...profile, legalName: e.target.value })}
                  placeholder="Business Name"
                />
              </Field>
              <Field label="Display / Trade Name" required>
                <Input
                  disabled={!canEdit}
                  value={profile.tradeName ?? profile.businessName ?? ''}
                  onChange={(e) =>
                    setProfile({ ...profile, tradeName: e.target.value, businessName: e.target.value })
                  }
                  placeholder="Trade Name"
                />
              </Field>
              <Field label="Business Type">
                <Select
                  disabled={!canEdit}
                  value={profile.businessType || 'Proprietorship'}
                  onChange={(e) => setProfile({ ...profile, businessType: e.target.value })}
                >
                  {BUSINESS_TYPES.map((t) => (
                    <option key={t} value={t}>{t}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Website">
                <Input
                  disabled={!canEdit}
                  value={profile.website || ''}
                  onChange={(e) => setProfile({ ...profile, website: e.target.value })}
                  placeholder="Website URL"
                />
              </Field>
              <Field
                label="GSTIN"
                error={errors.gstin}
                hint="Format & state-code validation only (not government portal verification)."
              >
                <Input
                  disabled={!canEdit}
                  value={profile.gstin || ''}
                  onChange={(e) => {
                    const nextGstin = e.target.value.toUpperCase();
                    const next = { ...profile, gstin: nextGstin };
                    if (nextGstin.length === 15 && !profile.pan) {
                      next.pan = nextGstin.slice(2, 12);
                    }
                    setProfile(next);
                  }}
                  placeholder="GSTIN"
                  maxLength={15}
                  className="font-mono uppercase"
                />
              </Field>
              <Field label="PAN" error={errors.pan} hint="10-character Indian PAN (e.g. AABCS1429B).">
                <Input
                  disabled={!canEdit}
                  value={profile.pan || ''}
                  onChange={(e) => setProfile({ ...profile, pan: e.target.value.toUpperCase() })}
                  placeholder="PAN"
                  maxLength={10}
                  className="font-mono uppercase"
                />
              </Field>
              <Field label="Phone">
                <Input
                  disabled={!canEdit}
                  value={profile.phone || ''}
                  onChange={(e) => setProfile({ ...profile, phone: e.target.value })}
                  placeholder="Phone Number"
                />
              </Field>
              <Field label="Business Email">
                <Input
                  disabled={!canEdit}
                  type="email"
                  value={profile.email || ''}
                  onChange={(e) => setProfile({ ...profile, email: e.target.value })}
                  placeholder="Email Address"
                />
              </Field>
              <Field label="Registered State" required>
                <Select
                  disabled={!canEdit}
                  value={profile.state || 'Gujarat'}
                  onChange={(e) => {
                    const nextState = e.target.value;
                    setProfile({
                      ...profile,
                      state: nextState,
                      stateCode: getStateCode(nextState) || '24',
                    });
                  }}
                >
                  {INDIAN_STATES.map((s) => (
                    <option key={s} value={s}>
                      {s} ({getStateCode(s)})
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="State Code">
                  <Input
                    disabled
                    value={profile.stateCode || getStateCode(profile.state) || '24'}
                    className="font-mono bg-slate-50"
                  />
                </Field>
                <Field label="PIN Code" error={errors.pincode}>
                  <Input
                    disabled={!canEdit}
                    value={profile.pincode || ''}
                    onChange={(e) => setProfile({ ...profile, pincode: e.target.value })}
                    placeholder="PIN Code"
                    maxLength={6}
                    className="font-mono"
                  />
                </Field>
              </div>
              <Field label="City">
                <Input
                  disabled={!canEdit}
                  value={profile.city || ''}
                  onChange={(e) => setProfile({ ...profile, city: e.target.value })}
                  placeholder="City"
                />
              </Field>
              <Field label="Default Place of Supply">
                <Select
                  disabled={!canEdit}
                  value={profile.defaultPlaceOfSupply || profile.state || 'Gujarat'}
                  onChange={(e) => setProfile({ ...profile, defaultPlaceOfSupply: e.target.value })}
                >
                  {INDIAN_STATES.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </Select>
              </Field>
            </div>

            <Field label="Registered Address">
              <Textarea
                disabled={!canEdit}
                rows={2}
                value={profile.address || ''}
                onChange={(e) => setProfile({ ...profile, address: e.target.value })}
              />
            </Field>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field label="UPI ID (for Invoice QR)">
                <Input
                  disabled={!canEdit}
                  value={profile.upiId || ''}
                  onChange={(e) => setProfile({ ...profile, upiId: e.target.value })}
                  placeholder="UPI ID"
                  className="font-mono"
                />
              </Field>
              <Field label="Authorized Signatory Name">
                <Input
                  disabled={!canEdit}
                  value={profile.authorizedSignatoryName || ''}
                  onChange={(e) => setProfile({ ...profile, authorizedSignatoryName: e.target.value })}
                  placeholder="Account Holder Name"
                />
              </Field>
              <Field label="Signatory Designation">
                <Input
                  disabled={!canEdit}
                  value={profile.authorizedSignatoryDesignation || ''}
                  onChange={(e) => setProfile({ ...profile, authorizedSignatoryDesignation: e.target.value })}
                  placeholder="Designation"
                />
              </Field>
              <Field label="Authorized Signature Image">
                <div className="flex items-center gap-2">
                  <label className="inline-flex items-center gap-1.5 px-2.5 py-2 rounded-md border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-[#111827] cursor-pointer">
                    <Upload className="w-3.5 h-3.5" /> {profile.signatureUrl ? 'Change' : 'Upload'}
                    <input
                      type="file"
                      accept="image/*"
                      disabled={!canEdit}
                      onChange={handleImageFileSelect('signatureUrl', 'Signature')}
                      className="hidden"
                    />
                  </label>
                  {profile.signatureUrl && (
                    <img
                      src={profile.signatureUrl}
                      alt="Signature preview"
                      className="h-8 w-20 object-contain border border-slate-200 rounded bg-white px-1"
                    />
                  )}
                  {profile.signatureUrl && canEdit && (
                    <button
                      type="button"
                      onClick={() => setProfile({ ...profile, signatureUrl: '' })}
                      className="text-xs text-slate-400 hover:text-[#DC2626] cursor-pointer"
                      title="Remove signature"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>
              </Field>
            </div>

            <Field label="Bank Account Details (Account No, IFSC, Bank & Branch)">
              <Textarea
                disabled={!canEdit}
                rows={2}
                value={profile.bankDetails || ''}
                onChange={(e) => setProfile({ ...profile, bankDetails: e.target.value })}
                placeholder="Bank Details"
              />
            </Field>

            <Field label="Default Terms & Conditions">
              <Textarea
                disabled={!canEdit}
                rows={3}
                value={profile.defaultTerms || ''}
                onChange={(e) => setProfile({ ...profile, defaultTerms: e.target.value })}
              />
            </Field>
          </div>
        </Card>

        {/* Right Column: Organization Settings, Tax Config & Audit Log */}
        <div className="lg:col-span-5 space-y-6">
          <Card>
            <CardHeader
              title="Organization & Document Numbering"
              subtitle="Scoped strictly to the active organization."
            />
            <div className="p-5 space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2">
                  <Field label="Organization Name" required error={errors.organizationName}>
                    <Input
                      disabled={!canEdit}
                      value={settings.organizationName || ''}
                      onChange={(e) => setSettings({ ...settings, organizationName: e.target.value })}
                    />
                  </Field>
                </div>
                <Field label="Currency">
                  <Select
                    disabled={!canEdit}
                    value={settings.currency || 'INR'}
                    onChange={(e) => setSettings({ ...settings, currency: e.target.value })}
                  >
                    {CURRENCIES.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </Select>
                </Field>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <Field label="Fiscal Year Label">
                  <Input
                    disabled={!canEdit}
                    value={settings.fiscalYearLabel || '2026'}
                    onChange={(e) => setSettings({ ...settings, fiscalYearLabel: e.target.value })}
                    className="font-mono"
                  />
                </Field>
                <Field label="WhatsApp Country Code">
                  <Input
                    disabled={!canEdit}
                    value={settings.whatsappCountryCode || '91'}
                    onChange={(e) => setSettings({ ...settings, whatsappCountryCode: e.target.value })}
                    className="font-mono"
                  />
                </Field>
              </div>

              <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-[#111827]">Invoice Numbering</span>
                  <span className="font-mono text-[#2563EB] bg-white px-2 py-0.5 rounded border border-slate-200">
                    {invoiceSample}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <Field label="Prefix" error={errors.invoicePrefix}>
                    <Input
                      disabled={!canEdit}
                      value={settings.invoicePrefix || 'INV'}
                      onChange={(e) =>
                        setSettings({ ...settings, invoicePrefix: e.target.value.toUpperCase() })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Suffix" hint="Used when the pattern includes {SUFFIX}.">
                    <Input
                      disabled={!canEdit}
                      value={settings.invoiceSuffix || ''}
                      onChange={(e) => setSettings({ ...settings, invoiceSuffix: e.target.value })}
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Start #">
                    <Input
                      disabled={!canEdit}
                      type="number"
                      min={1}
                      value={settings.invoiceStartNumber ?? 1}
                      onChange={(e) =>
                        setSettings({ ...settings, invoiceStartNumber: Number(e.target.value) })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Padding">
                    <Input
                      disabled={!canEdit}
                      type="number"
                      min={1}
                      max={12}
                      value={settings.invoicePadding ?? 4}
                      onChange={(e) => setSettings({ ...settings, invoicePadding: Number(e.target.value) })}
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                </div>
                <Field label="Custom pattern" hint="Tokens: {PREFIX}, {SUFFIX}, {YYYY}, {YY}, {MM}, {DD}, {SEQ}, {####}. Text and separators are literal.">
                  <Input
                    disabled={!canEdit}
                    maxLength={128}
                    value={settings.invoiceNumberPattern || ''}
                    onChange={(e) => setSettings({ ...settings, invoiceNumberPattern: e.target.value })}
                    placeholder="Leave blank to keep the current default format"
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <div className="text-[11px] text-[#64748B]">
                  Next number preview: <span className="font-mono text-[#111827]">{invoiceSample}</span>
                </div>
              </div>

              <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-[#111827]">Quotation Numbering</span>
                  <span className="font-mono text-[#2563EB] bg-white px-2 py-0.5 rounded border border-slate-200">
                    {quotationSample}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <Field label="Prefix" error={errors.quotationPrefix}>
                    <Input
                      disabled={!canEdit}
                      value={settings.quotationPrefix || 'QUO'}
                      onChange={(e) =>
                        setSettings({ ...settings, quotationPrefix: e.target.value.toUpperCase() })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Suffix" hint="Used when the pattern includes {SUFFIX}.">
                    <Input
                      disabled={!canEdit}
                      value={settings.quotationSuffix || ''}
                      onChange={(e) => setSettings({ ...settings, quotationSuffix: e.target.value })}
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Start #">
                    <Input
                      disabled={!canEdit}
                      type="number"
                      min={1}
                      value={settings.quotationStartNumber ?? 1}
                      onChange={(e) =>
                        setSettings({ ...settings, quotationStartNumber: Number(e.target.value) })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                  <Field label="Padding">
                    <Input
                      disabled={!canEdit}
                      type="number"
                      min={1}
                      max={12}
                      value={settings.quotationPadding ?? 4}
                      onChange={(e) =>
                        setSettings({ ...settings, quotationPadding: Number(e.target.value) })
                      }
                      className="h-8 text-xs font-mono"
                    />
                  </Field>
                </div>
                <Field label="Custom pattern" hint="Tokens: {PREFIX}, {SUFFIX}, {YYYY}, {YY}, {MM}, {DD}, {SEQ}, {####}. Text and separators are literal.">
                  <Input
                    disabled={!canEdit}
                    maxLength={128}
                    value={settings.quotationNumberPattern || ''}
                    onChange={(e) => setSettings({ ...settings, quotationNumberPattern: e.target.value })}
                    placeholder="Leave blank to keep the current default format"
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <div className="text-[11px] text-[#64748B]">
                  Next number preview: <span className="font-mono text-[#111827]">{quotationSample}</span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <Field label="Default Payment Terms">
                  <Select
                    disabled={!canEdit}
                    value={settings.defaultPaymentTerms || 'Net 15'}
                    onChange={(e) => {
                      const opt = PAYMENT_TERMS_OPTIONS.find((o) => o.label === e.target.value);
                      setSettings({
                        ...settings,
                        defaultPaymentTerms: e.target.value,
                        defaultPaymentTermsDays: opt ? opt.days : settings.defaultPaymentTermsDays,
                      });
                    }}
                  >
                    {PAYMENT_TERMS_OPTIONS.map((o) => (
                      <option key={o.label} value={o.label}>{o.label}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Due Days">
                  <Input
                    disabled={!canEdit}
                    type="number"
                    min={0}
                    max={365}
                    value={settings.defaultPaymentTermsDays ?? 15}
                    onChange={(e) =>
                      setSettings({ ...settings, defaultPaymentTermsDays: Number(e.target.value) })
                    }
                    className="font-mono"
                  />
                </Field>
              </div>

              <div className="pt-1 space-y-2 border-t border-slate-100">
                <div className="text-xs font-semibold text-[#111827] pt-1">Document Display Preferences</div>
                <label className="flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                  <input
                    disabled={!canEdit}
                    type="checkbox"
                    checked={Boolean(settings.showBankDetails ?? true)}
                    onChange={(e) => setSettings({ ...settings, showBankDetails: e.target.checked })}
                  />
                  Show Bank Account details on issued documents
                </label>
                <label className="flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                  <input
                    disabled={!canEdit}
                    type="checkbox"
                    checked={Boolean(settings.showUpiQr ?? true)}
                    onChange={(e) => setSettings({ ...settings, showUpiQr: e.target.checked })}
                  />
                  Include UPI Payment QR payload
                </label>
                <label className="flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                  <input
                    disabled={!canEdit}
                    type="checkbox"
                    checked={Boolean(settings.showSignature ?? true)}
                    onChange={(e) => setSettings({ ...settings, showSignature: e.target.checked })}
                  />
                  Display Authorized Signatory block
                </label>
              </div>

              <Field label="Default Document Notes">
                <Textarea
                  disabled={!canEdit}
                  rows={2}
                  value={settings.defaultDocumentNotes || ''}
                  onChange={(e) => setSettings({ ...settings, defaultDocumentNotes: e.target.value })}
                  placeholder="Thank you for your business."
                />
              </Field>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Indian GST & Tax Defaults"
              subtitle="Backend-enforced Decimal precision across standard Indian GST slabs."
              action={<ReceiptIndianRupee className="w-4 h-4 text-[#2563EB]" />}
            />
            <div className="p-5 space-y-3.5">
              <div className="grid grid-cols-2 gap-3 items-end">
                <Field label="Default GST Slab">
                  <Select
                    disabled={!canEdit}
                    value={settings.defaultGstRate ?? 18}
                    onChange={(e) =>
                      setSettings({ ...settings, defaultGstRate: Number(e.target.value) })
                    }
                  >
                    {standardSlabs.map((rate) => (
                      <option key={rate} value={rate}>{rate}% GST</option>
                    ))}
                  </Select>
                </Field>
                <label className="flex items-center gap-2 text-xs text-[#111827] h-9 cursor-pointer">
                  <input
                    disabled={!canEdit}
                    type="checkbox"
                    checked={Boolean(settings.defaultGstEnabled ?? true)}
                    onChange={(e) => setSettings({ ...settings, defaultGstEnabled: e.target.checked })}
                  />
                  GST enabled by default
                </label>
              </div>

              <label className="flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                <input
                  disabled={!canEdit}
                  type="checkbox"
                  checked={Boolean(settings.taxInclusiveDefault)}
                  onChange={(e) => setSettings({ ...settings, taxInclusiveDefault: e.target.checked })}
                />
                Default new items to GST tax-inclusive pricing
              </label>

              <label className="flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                <input
                  disabled={!canEdit}
                  type="checkbox"
                  checked={Boolean(settings.roundOffEnabled)}
                  onChange={(e) => setSettings({ ...settings, roundOffEnabled: e.target.checked })}
                />
                Round grand total to nearest INR rupee
              </label>

              <div className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-[11px] text-[#475569] space-y-1">
                <div className="font-semibold text-[#111827]">Supply Calculation Rules</div>
                <div>• {taxConfig?.supplyRules?.intraState || 'CGST (50%) + SGST (50%) when business state matches Place of Supply.'}</div>
                <div>• {taxConfig?.supplyRules?.interState || 'IGST (100%) when business state differs from Place of Supply.'}</div>
                <div className="pt-0.5 text-[#64748B]">
                  Allowed GST Slabs: {standardSlabs.map((r) => `${r}%`).join(', ')}
                </div>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader title="Audit Log" subtitle="Recent organization security & master data events" />
            <div className="divide-y divide-slate-100 max-h-64 overflow-y-auto">
              {(data?.auditLogs || []).map((log) => (
                <div key={log.id} className="px-4 py-2.5 text-xs">
                  <div className="font-medium text-[#111827] font-mono">{log.action}</div>
                  <div className="text-[#64748B] mt-0.5">
                    {log.userName || 'System'} · {formatDate(log.createdAt, 'dd MMM, HH:mm')}
                  </div>
                </div>
              ))}
              {!(data?.auditLogs || []).length && (
                <div className="px-4 py-6 text-xs text-center text-[#64748B]">No audit events recorded yet.</div>
              )}
            </div>
          </Card>
        </div>
      </div>

      {/* Create New Organization Modal */}
      <Modal open={newOrgOpen} onClose={() => setNewOrgOpen(false)} title="Create New Organization">
        <div className="space-y-4">
          <Field label="Organization / Business Name" required>
            <div className="relative">
              <Building2 className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <Input
                className="pl-9"
                value={newOrgName}
                onChange={(e) => setNewOrgName(e.target.value)}
                placeholder="Business Name"
              />
            </div>
          </Field>
          <Field label="Home State">
            <Select value={newOrgState} onChange={(e) => setNewOrgState(e.target.value)}>
              {INDIAN_STATES.map((s) => (
                <option key={s} value={s}>
                  {s} ({getStateCode(s)})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="GSTIN (Optional)">
            <Input
              value={newOrgGstin}
              onChange={(e) => setNewOrgGstin(e.target.value.toUpperCase())}
              placeholder="GSTIN"
              maxLength={15}
              className="font-mono uppercase"
            />
          </Field>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setNewOrgOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              disabled={createOrgMutation.isPending || newOrgName.trim().length < 2}
              onClick={() => createOrgMutation.mutate()}
            >
              {createOrgMutation.isPending ? 'Creating...' : 'Create Workspace'}
            </Button>
          </div>
        </div>
      </Modal>

      {/* Indian State & UT GST Code Quick Reference Modal */}
      <Modal
        open={stateCodesOpen}
        onClose={() => setStateCodesOpen(false)}
        title="Indian States & UT GST Codes"
        subtitle="Used for automatic GSTIN prefix validation and Intra-State vs Inter-State tax determination."
        maxWidth="max-w-2xl"
      >
        <div className="max-h-96 overflow-y-auto border border-slate-200 rounded-lg divide-y divide-slate-100">
          <div className="grid grid-cols-1 sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-slate-100">
            {stateCatalog.map((st) => (
              <div key={st.code} className="px-3.5 py-2 flex items-center justify-between text-xs border-b border-slate-100">
                <span className="text-[#111827]">{st.name}</span>
                <span className="font-mono font-semibold text-[#2563EB] bg-[#EFF6FF] px-2 py-0.5 rounded">
                  {st.code}
                </span>
              </div>
            ))}
          </div>
        </div>
      </Modal>
    </form>
  );
}
