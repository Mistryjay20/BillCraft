import { useState, useEffect } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Plus, Search, Pencil, Eye, MapPin, Trash2 } from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import {
  CUSTOMER_TYPES,
  GST_REGISTRATION_TYPES,
  INDIAN_STATES,
  formatDate,
  formatINR,
  getStateCode,
  isValidGstin,
  isValidPan,
  isValidPincode,
  stripStateCodeSuffix,
} from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';
import { DataTable } from '../../components/ui/DataTable.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

const EMPTY_FORM = {
  customerName: '',
  businessName: '',
  customerType: 'Business',
  gstRegistrationType: 'Unregistered',
  phone: '',
  alternatePhone: '',
  email: '',
  alternateEmail: '',
  gstin: '',
  pan: '',
  billingAddress: '',
  shippingAddress: '',
  state: 'Gujarat',
  stateCode: '24',
  pincode: '',
  notes: '',
  addresses: [],
};

function createEmptyAddress(defaultState = 'Gujarat') {
  return {
    addressType: 'Shipping',
    label: 'Branch / Shipping',
    line1: '',
    city: '',
    state: defaultState,
    stateCode: getStateCode(defaultState) || '24',
    pincode: '',
    contactPerson: '',
    phone: '',
    isDefault: false,
  };
}

export function CustomersPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { activeOrgId, organizations } = useAuthStore();
  const currentOrgRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Owner';
  const canWrite = currentOrgRole !== 'Viewer';

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('Active');
  const [customerTypeFilter, setCustomerTypeFilter] = useState('');
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [profileCustomer, setProfileCustomer] = useState(null);
  const [profileTab, setProfileTab] = useState('invoices');
  const [profileInvFilter, setProfileInvFilter] = useState('all');

  useEffect(() => {
    if (searchParams.get('action') === 'new' && canWrite) {
      setEditing(null);
      setForm(EMPTY_FORM);
      setFormErrors({});
      setFormOpen(true);
      setSearchParams({});
    }
  }, [searchParams, setSearchParams, canWrite]);

  const { data, isLoading } = useQuery({
    queryKey: ['customers', activeOrgId, search, statusFilter, customerTypeFilter],
    queryFn: () => {
      const includeArchived = statusFilter !== 'Active';
      const statusParam = statusFilter === 'All' ? '' : statusFilter;
      return apiRequest(
        `/customers?search=${encodeURIComponent(search)}&includeArchived=${includeArchived}&status=${encodeURIComponent(statusParam)}&customerType=${encodeURIComponent(customerTypeFilter)}`
      );
    },
    enabled: Boolean(activeOrgId),
  });

  const { data: profileDocs } = useQuery({
    queryKey: ['customer-docs', profileCustomer?.id],
    queryFn: () => apiRequest(`/customers/${profileCustomer.id}/documents`),
    enabled: Boolean(profileCustomer?.id),
  });

  const validateCustomerForm = () => {
    const errs = {};
    if (!form.customerName.trim()) errs.customerName = 'Contact person name is required.';
    if (!form.phone.trim()) errs.phone = 'Primary phone number is required.';
    const stCode = form.stateCode || getStateCode(form.state);
    const cleanGstin = (form.gstin || '').trim().toUpperCase();
    const cleanPan = (form.pan || '').trim().toUpperCase();
    if (cleanGstin) {
      if (!isValidGstin(cleanGstin)) {
        errs.gstin = 'Must match 15-char Indian GSTIN format.';
      } else if (stCode && cleanGstin.slice(0, 2) !== stCode) {
        errs.gstin = `GSTIN prefix (${cleanGstin.slice(0, 2)}) must match ${form.state} code (${stCode}).`;
      }
    }
    if (cleanPan) {
      if (!isValidPan(cleanPan)) {
        errs.pan = 'Must match 10-char Indian PAN format.';
      } else if (cleanGstin && cleanGstin.length === 15 && cleanGstin.slice(2, 12) !== cleanPan) {
        errs.pan = `PAN must match embedded GSTIN segment (${cleanGstin.slice(2, 12)}).`;
      }
    }
    if (form.pincode && !isValidPincode(form.pincode)) {
      errs.pincode = 'PIN code must be 6 digits and not start with 0.';
    }
    setFormErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const saveMutation = useMutation({
    mutationFn: (payload) =>
      editing
        ? apiRequest(`/customers/${editing.id}`, { method: 'PUT', body: payload })
        : apiRequest('/customers', { method: 'POST', body: payload }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['customers'] });
      setFormOpen(false);
      setEditing(null);
      toast.success(editing ? 'Customer updated' : 'Customer added');
    },
    onError: (err) => toast.error(err.message),
  });

  const archiveMutation = useMutation({
    mutationFn: ({ id, archive }) =>
      archive
        ? apiRequest(`/customers/${id}`, { method: 'DELETE' })
        : apiRequest(`/customers/${id}`, { method: 'PUT', body: { isArchived: false } }),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['customers'] });
      toast.success(vars.archive ? 'Customer archived' : 'Customer restored');
    },
    onError: (err) => toast.error(err.message),
  });

  const permanentDeleteMutation = useMutation({
    mutationFn: (id) => apiRequest(`/customers/${id}?permanent=true`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['customers'] });
      setProfileCustomer(null);
      toast.success('Customer permanently deleted');
    },
    onError: (err) => toast.error(err.message),
  });

  const openAddModal = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    setFormErrors({});
    setFormOpen(true);
  };

  const openEdit = (row) => {
    const cleanState = stripStateCodeSuffix(row.state) || 'Gujarat';
    setEditing(row);
    setForm({
      customerName: row.customerName || '',
      businessName: row.businessName || '',
      customerType: row.customerType || 'Business',
      gstRegistrationType: row.gstRegistrationType || 'Unregistered',
      phone: row.phone || '',
      alternatePhone: row.alternatePhone || '',
      email: row.email || '',
      alternateEmail: row.alternateEmail || '',
      gstin: row.gstin || '',
      pan: row.pan || '',
      billingAddress: row.billingAddress || '',
      shippingAddress: row.shippingAddress || '',
      state: cleanState,
      stateCode: row.stateCode || getStateCode(cleanState) || '24',
      pincode: row.pincode || '',
      notes: row.notes || '',
      addresses: Array.isArray(row.addresses)
        ? row.addresses.map((a) => ({
            addressType: a.addressType || 'Billing',
            label: a.label || a.addressType || 'Billing',
            line1: a.line1 || '',
            city: a.city || '',
            state: stripStateCodeSuffix(a.state) || cleanState,
            stateCode: a.stateCode || getStateCode(a.state) || '24',
            pincode: a.pincode || '',
            contactPerson: a.contactPerson || '',
            phone: a.phone || '',
            isDefault: Boolean(a.isDefault),
          }))
        : [],
    });
    setFormErrors({});
    setFormOpen(true);
  };

  const handleFormSubmit = (e) => {
    e.preventDefault();
    if (!validateCustomerForm()) {
      toast.error('Please fix the highlighted customer validation errors.');
      return;
    }

    // Build synchronized addresses list preserving user-added additional addresses alongside primary billing/shipping
    const cleanExtraAddresses = (form.addresses || []).filter((a) => (a.line1 || '').trim());
    let finalAddresses = cleanExtraAddresses;

    if (finalAddresses.length === 0 && (form.billingAddress.trim() || form.shippingAddress.trim())) {
      const built = [];
      if (form.billingAddress.trim()) {
        built.push({
          addressType: 'Billing',
          label: 'Primary Billing',
          line1: form.billingAddress.trim(),
          state: form.state,
          stateCode: form.stateCode || getStateCode(form.state),
          pincode: form.pincode.trim(),
          contactPerson: form.customerName.trim(),
          phone: form.phone.trim(),
          isDefault: true,
        });
      }
      if (form.shippingAddress.trim() && form.shippingAddress.trim() !== form.billingAddress.trim()) {
        built.push({
          addressType: 'Shipping',
          label: 'Primary Shipping',
          line1: form.shippingAddress.trim(),
          state: form.state,
          stateCode: form.stateCode || getStateCode(form.state),
          pincode: form.pincode.trim(),
          contactPerson: form.customerName.trim(),
          phone: form.phone.trim(),
          isDefault: true,
        });
      }
      finalAddresses = built;
    }

    const payload = {
      customerName: form.customerName.trim(),
      businessName: (form.businessName || form.customerName).trim(),
      customerType: form.customerType,
      gstRegistrationType: form.gstRegistrationType,
      phone: form.phone.trim(),
      alternatePhone: form.alternatePhone.trim(),
      email: form.email.trim(),
      alternateEmail: form.alternateEmail.trim(),
      gstin: form.gstin.trim().toUpperCase(),
      pan: form.pan.trim().toUpperCase(),
      billingAddress: form.billingAddress.trim(),
      shippingAddress: (form.shippingAddress || form.billingAddress).trim(),
      state: form.state,
      stateCode: form.stateCode || getStateCode(form.state) || '24',
      pincode: form.pincode.trim(),
      notes: form.notes.trim(),
      addresses: finalAddresses,
    };
    saveMutation.mutate(payload);
  };

  const columns = [
    {
      accessorKey: 'businessName',
      header: 'Customer / Company',
      cell: ({ row }) => (
        <div>
          <div className="font-medium text-[#111827]">
            {row.original.businessName || row.original.customerName}
          </div>
          <div className="text-xs text-[#64748B]">
            {row.original.customerName} · {row.original.customerType || 'Business'} ·{' '}
            {row.original.gstRegistrationType || 'Unregistered'}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'phone',
      header: 'Contact',
      cell: ({ row }) => (
        <div className="text-xs">
          <div className="font-mono text-[#111827]">{row.original.phone}</div>
          <div className="text-[#64748B]">{row.original.email || '—'}</div>
        </div>
      ),
    },
    {
      accessorKey: 'gstin',
      header: 'GSTIN / PAN',
      cell: ({ row }) => (
        <div className="text-xs font-mono">
          <div className="text-[#111827]">{row.original.gstin || 'Unregistered'}</div>
          {row.original.pan && <div className="text-[#64748B]">PAN: {row.original.pan}</div>}
        </div>
      ),
    },
    {
      accessorKey: 'state',
      header: 'Location & Addresses',
      cell: ({ row }) => {
        const addrCount = Array.isArray(row.original.addresses) ? row.original.addresses.length : 0;
        return (
          <div className="text-xs text-[#475569]">
            <div>
              {row.original.state} ({row.original.stateCode || getStateCode(row.original.state) || '—'})
            </div>
            <div className="text-[#64748B]">
              {row.original.pincode ? `PIN ${row.original.pincode} · ` : ''}
              {addrCount} saved address{addrCount === 1 ? '' : 'es'}
            </div>
          </div>
        );
      },
    },
    {
      accessorKey: 'status',
      header: 'Status',
      cell: ({ row }) => <StatusLabel status={row.original.isArchived ? 'Archived' : 'Active'} />,
    },
    {
      id: 'actions',
      header: '',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="inline-flex items-center gap-1">
          <button
            type="button"
            onClick={() => {
              setProfileTab('invoices');
              setProfileInvFilter('all');
              setProfileCustomer(row.original);
            }}
            className="p-1.5 text-slate-500 hover:text-[#2563EB] hover:bg-slate-100 rounded-md cursor-pointer"
            title="View Profile & History"
          >
            <Eye className="w-4 h-4" />
          </button>
          {canWrite && (
            <>
              <button
                type="button"
                onClick={() => openEdit(row.original)}
                className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
                title="Edit Customer"
              >
                <Pencil className="w-4 h-4" />
              </button>
            </>
          )}
        </div>
      ),
    },
  ];

  const resolvedProfile = profileDocs?.customer || profileCustomer;

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Customers</h2>
          <p className="text-sm text-[#64748B]">
            Manage customer billing profiles, GST registrations, multiple addresses, and transaction history.
          </p>
        </div>
        {canWrite && (
          <Button onClick={openAddModal}>
            <Plus className="w-4 h-4" />
            Add Customer
          </Button>
        )}
      </div>

      <Card className="p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name, company, phone, email, or GSTIN..."
          />
        </div>
        <Select
          value={customerTypeFilter}
          onChange={(e) => setCustomerTypeFilter(e.target.value)}
          className="w-40"
        >
          <option value="">All Types</option>
          {CUSTOMER_TYPES.map((t) => (
            <option key={t} value={t}>{t}</option>
          ))}
        </Select>
        <Select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-40"
        >
          <option value="Active">Active Only</option>
          <option value="Archived">Archived Only</option>
          <option value="All">All Statuses</option>
        </Select>
      </Card>

      <Card>
        <DataTable
          columns={columns}
          data={data?.items || []}
          isLoading={isLoading}
          emptyTitle="No matching customers found"
          emptyDescription="Add your first customer or adjust your filters to manage billing records."
          emptyAction={canWrite ? <Button onClick={openAddModal}>Add Customer</Button> : null}
        />
      </Card>

      {/* Add / Edit Customer Modal */}
      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editing ? 'Edit Customer' : 'Add Customer'}
        subtitle="Indian GSTIN and PAN are validated for format and state-code consistency."
        maxWidth="max-w-3xl"
      >
        <form onSubmit={handleFormSubmit} className="space-y-5 max-h-[75vh] overflow-y-auto pr-1">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Contact Person Name" required error={formErrors.customerName}>
              <Input
                required
                value={form.customerName}
                onChange={(e) => setForm({ ...form, customerName: e.target.value })}
                placeholder="Customer Name"
              />
            </Field>
            <Field label="Business / Company Name">
              <Input
                value={form.businessName}
                onChange={(e) => setForm({ ...form, businessName: e.target.value })}
                placeholder="Business Name"
              />
            </Field>
            <Field label="Customer Type">
              <Select
                value={form.customerType}
                onChange={(e) => setForm({ ...form, customerType: e.target.value })}
              >
                {CUSTOMER_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </Select>
            </Field>
            <Field label="GST Registration Type">
              <Select
                value={form.gstRegistrationType}
                onChange={(e) => setForm({ ...form, gstRegistrationType: e.target.value })}
              >
                {GST_REGISTRATION_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </Select>
            </Field>
            <Field label="Primary Phone" required error={formErrors.phone}>
              <Input
                required
                value={form.phone}
                onChange={(e) => setForm({ ...form, phone: e.target.value })}
                placeholder="Phone Number"
              />
            </Field>
            <Field label="Alternate Phone">
              <Input
                value={form.alternatePhone}
                onChange={(e) => setForm({ ...form, alternatePhone: e.target.value })}
                placeholder="Alternate Phone Number"
              />
            </Field>
            <Field label="Primary Email">
              <Input
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="Email Address"
              />
            </Field>
            <Field label="Alternate Email">
              <Input
                type="email"
                value={form.alternateEmail}
                onChange={(e) => setForm({ ...form, alternateEmail: e.target.value })}
                placeholder="Alternate Email Address"
              />
            </Field>
            <Field label="GSTIN (Optional)" error={formErrors.gstin} hint="Format & state-code check only.">
              <Input
                value={form.gstin}
                onChange={(e) => {
                  const nextGstin = e.target.value.toUpperCase();
                  const next = { ...form, gstin: nextGstin };
                  if (nextGstin.length === 15) {
                    if (!form.pan) next.pan = nextGstin.slice(2, 12);
                    if (form.gstRegistrationType === 'Unregistered') next.gstRegistrationType = 'Regular';
                  }
                  setForm(next);
                }}
                placeholder="GSTIN"
                maxLength={15}
                className="font-mono uppercase"
              />
            </Field>
            <Field label="PAN (Optional)" error={formErrors.pan}>
              <Input
                value={form.pan}
                onChange={(e) => setForm({ ...form, pan: e.target.value.toUpperCase() })}
                placeholder="PAN"
                maxLength={10}
                className="font-mono uppercase"
              />
            </Field>
            <Field label="State" required>
              <Select
                value={form.state}
                onChange={(e) => {
                  const st = e.target.value;
                  setForm({ ...form, state: st, stateCode: getStateCode(st) || '24' });
                }}
              >
                {INDIAN_STATES.map((st) => (
                  <option key={st} value={st}>
                    {st} ({getStateCode(st)})
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="State Code">
                <Input disabled value={form.stateCode || getStateCode(form.state)} className="font-mono bg-slate-50" />
              </Field>
              <Field label="Pincode" error={formErrors.pincode}>
                <Input
                  value={form.pincode}
                  onChange={(e) => setForm({ ...form, pincode: e.target.value })}
                  placeholder="PIN Code"
                  maxLength={6}
                  className="font-mono"
                />
              </Field>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="Primary Billing Address">
              <Textarea
                rows={2}
                value={form.billingAddress}
                onChange={(e) => setForm({ ...form, billingAddress: e.target.value })}
              />
            </Field>
            <Field label="Primary Shipping Address">
              <Textarea
                rows={2}
                value={form.shippingAddress}
                onChange={(e) => setForm({ ...form, shippingAddress: e.target.value })}
                placeholder="Leave blank if same as billing"
              />
            </Field>
          </div>

          {/* Multiple Saved Addresses Manager */}
          <div className="p-3.5 bg-slate-50 border border-slate-200 rounded-xl space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-[#111827] flex items-center gap-1.5">
                  <MapPin className="w-3.5 h-3.5 text-[#2563EB]" />
                  Additional Billing / Shipping / Branch Addresses
                </div>
                <div className="text-[11px] text-[#64748B]">
                  Add multiple delivery warehouses, branch offices, or alternate billing locations.
                </div>
              </div>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() =>
                  setForm({
                    ...form,
                    addresses: [...(form.addresses || []), createEmptyAddress(form.state)],
                  })
                }
              >
                <Plus className="w-3.5 h-3.5" /> Add Address
              </Button>
            </div>

            {(form.addresses || []).map((addr, idx) => (
              <div key={idx} className="p-3 bg-white border border-slate-200 rounded-lg space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Select
                      value={addr.addressType}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = { ...addr, addressType: e.target.value };
                        setForm({ ...form, addresses: next });
                      }}
                      className="h-8 text-xs w-32"
                    >
                      <option value="Billing">Billing</option>
                      <option value="Shipping">Shipping</option>
                      <option value="Branch">Branch</option>
                      <option value="Warehouse">Warehouse</option>
                    </Select>
                    <Input
                      value={addr.label || ''}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = { ...addr, label: e.target.value };
                        setForm({ ...form, addresses: next });
                      }}
                      placeholder="Label (e.g. Surat Warehouse)"
                      className="h-8 text-xs w-48"
                    />
                  </div>
                  <div className="flex items-center gap-3">
                    <label className="inline-flex items-center gap-1.5 text-[11px] text-[#475569] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={Boolean(addr.isDefault)}
                        onChange={(e) => {
                          const next = [...form.addresses];
                          next[idx] = { ...addr, isDefault: e.target.checked };
                          setForm({ ...form, addresses: next });
                        }}
                      />
                      Default
                    </label>
                    <button
                      type="button"
                      onClick={() =>
                        setForm({
                          ...form,
                          addresses: form.addresses.filter((_, i) => i !== idx),
                        })
                      }
                      className="p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                      title="Remove address"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <div className="sm:col-span-5">
                    <Input
                      value={addr.line1}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = { ...addr, line1: e.target.value };
                        setForm({ ...form, addresses: next });
                      }}
                      placeholder="Street / Plot / Industrial Estate..."
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <Input
                      value={addr.city || ''}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = { ...addr, city: e.target.value };
                        setForm({ ...form, addresses: next });
                      }}
                      placeholder="City"
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <Select
                      value={addr.state || form.state}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = {
                          ...addr,
                          state: e.target.value,
                          stateCode: getStateCode(e.target.value) || '24',
                        };
                        setForm({ ...form, addresses: next });
                      }}
                      className="h-8 text-xs"
                    >
                      {INDIAN_STATES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </Select>
                  </div>
                  <div className="sm:col-span-2">
                    <Input
                      value={addr.pincode || ''}
                      onChange={(e) => {
                        const next = [...form.addresses];
                        next[idx] = { ...addr, pincode: e.target.value };
                        setForm({ ...form, addresses: next });
                      }}
                      placeholder="PIN"
                      maxLength={6}
                      className="h-8 text-xs font-mono"
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>

          <Field label="Internal Notes">
            <Textarea
              rows={2}
              value={form.notes}
              onChange={(e) => setForm({ ...form, notes: e.target.value })}
              placeholder="Credit terms, account manager remarks, delivery instructions..."
            />
          </Field>

          <div className="flex items-center justify-between gap-2 pt-2">
            {editing?.isArchived ? (
              <Button
                type="button"
                variant="secondary"
                onClick={() => archiveMutation.mutate({ id: editing.id, archive: false })}
              >
                Restore Customer
              </Button>
            ) : <span />}
            <Button type="button" variant="secondary" onClick={() => setFormOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? 'Saving...' : editing ? 'Save Changes' : 'Create Customer'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Customer Profile & Transaction History Modal */}
      <Modal
        open={Boolean(profileCustomer)}
        onClose={() => setProfileCustomer(null)}
        title={resolvedProfile?.businessName || resolvedProfile?.customerName || 'Customer Profile'}
        subtitle={`${resolvedProfile?.customerName || ''} · ${resolvedProfile?.customerType || 'Business'} · ${resolvedProfile?.gstRegistrationType || 'Unregistered'}`}
        maxWidth="max-w-4xl"
      >
        {resolvedProfile && (
          <div className="space-y-5 max-h-[78vh] overflow-y-auto pr-1">
            {/* Financial Summary KPIs */}
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              <div className="p-3 border border-slate-200 rounded-lg bg-white">
                <div className="text-[11px] text-[#64748B] font-medium">Total Invoiced</div>
                <div className="text-sm font-bold text-[#111827] tabular-nums mt-0.5">
                  {formatINR(profileDocs?.summary?.totalInvoicedAmount || 0)}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5">
                  {profileDocs?.summary?.issuedInvoiceCount ?? 0} issued
                </div>
              </div>
              <div className="p-3 border border-slate-200 rounded-lg bg-white">
                <div className="text-[11px] text-[#64748B] font-medium">Total Paid</div>
                <div className="text-sm font-bold text-[#16A34A] tabular-nums mt-0.5">
                  {formatINR(profileDocs?.summary?.totalPaidAmount || 0)}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5">
                  {profileDocs?.summary?.paymentCount ?? 0} payments
                </div>
              </div>
              <div className="p-3 border border-slate-200 rounded-lg bg-white">
                <div className="text-[11px] text-[#64748B] font-medium">Outstanding</div>
                <div className="text-sm font-bold text-[#D97706] tabular-nums mt-0.5">
                  {formatINR(profileDocs?.summary?.outstandingBalance || 0)}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5">
                  {profileDocs?.summary?.outstandingInvoiceCount ?? 0} open
                </div>
              </div>
              <div className="p-3 border border-slate-200 rounded-lg bg-white">
                <div className="text-[11px] text-[#64748B] font-medium">Overdue</div>
                <div className="text-sm font-bold text-[#DC2626] tabular-nums mt-0.5">
                  {formatINR(profileDocs?.summary?.overdueBalance || 0)}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5">
                  {profileDocs?.summary?.overdueInvoiceCount ?? 0} past due
                </div>
              </div>
              <div className="p-3 border border-slate-200 rounded-lg bg-white">
                <div className="text-[11px] text-[#64748B] font-medium">Last Activity</div>
                <div className="text-sm font-semibold text-[#111827] font-mono mt-0.5">
                  {profileDocs?.summary?.lastTransactionDate
                    ? formatDate(profileDocs.summary.lastTransactionDate)
                    : '—'}
                </div>
                <div className="text-[11px] text-[#64748B] mt-0.5">
                  {profileDocs?.summary?.quotationCount ?? 0} quotes ({profileDocs?.summary?.convertedQuotationCount ?? 0} conv)
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs bg-slate-50 border border-slate-200 rounded-lg p-4">
              <div>
                <div className="text-[#64748B] font-medium">GSTIN &amp; PAN</div>
                <div className="text-[#111827] font-mono mt-1">{resolvedProfile.gstin || 'Unregistered'}</div>
                {resolvedProfile.pan && (
                  <div className="text-[#475569] font-mono mt-0.5">PAN: {resolvedProfile.pan}</div>
                )}
                <div className="text-[#475569] mt-0.5">
                  {resolvedProfile.state} ({resolvedProfile.stateCode || getStateCode(resolvedProfile.state)}){' '}
                  {resolvedProfile.pincode}
                </div>
              </div>
              <div>
                <div className="text-[#64748B] font-medium">Contact Channels</div>
                <div className="text-[#111827] font-mono mt-1">{resolvedProfile.phone}</div>
                {resolvedProfile.alternatePhone && (
                  <div className="text-[#475569] font-mono mt-0.5">Alt: {resolvedProfile.alternatePhone}</div>
                )}
                <div className="text-[#475569] mt-0.5">{resolvedProfile.email || '—'}</div>
                {resolvedProfile.alternateEmail && (
                  <div className="text-[#475569] mt-0.5">{resolvedProfile.alternateEmail}</div>
                )}
              </div>
              <div>
                <div className="text-[#64748B] font-medium">Primary Billing Address</div>
                <div className="text-[#111827] mt-1">{resolvedProfile.billingAddress || '—'}</div>
                {resolvedProfile.notes && (
                  <div className="text-[#64748B] mt-1.5 italic">Note: {resolvedProfile.notes}</div>
                )}
              </div>
            </div>

            {/* Transaction Tabs */}
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
              <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg">
                {[
                  { id: 'invoices', label: `Invoices (${(profileDocs?.invoices || []).length})` },
                  { id: 'quotations', label: `Quotations (${(profileDocs?.quotations || []).length})` },
                  { id: 'payments', label: `Payment Ledger (${(profileDocs?.payments || []).length})` },
                  {
                    id: 'addresses',
                    label: `Addresses (${Array.isArray(resolvedProfile.addresses) ? resolvedProfile.addresses.length : 0})`,
                  },
                ].map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setProfileTab(t.id)}
                    className={`px-3 py-1.5 text-xs font-medium rounded-md cursor-pointer transition-colors ${
                      profileTab === t.id ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {profileTab === 'invoices' && (
                <Select
                  value={profileInvFilter}
                  onChange={(e) => setProfileInvFilter(e.target.value)}
                  className="w-40 h-8 text-xs"
                >
                  <option value="all">All Invoices</option>
                  <option value="outstanding">Outstanding Only</option>
                  <option value="overdue">Overdue Only</option>
                  <option value="paid">Paid Only</option>
                </Select>
              )}
            </div>

            {profileTab === 'invoices' && (
              <div className="border border-slate-200 rounded-lg divide-y divide-slate-100">
                {(profileDocs?.invoices || [])
                  .filter((inv) => {
                    if (profileInvFilter === 'outstanding') return Number(inv.outstandingBalance) > 0;
                    if (profileInvFilter === 'overdue') return Boolean(inv.isOverdue);
                    if (profileInvFilter === 'paid') return inv.paymentStatus === 'Paid';
                    return true;
                  })
                  .map((inv) => {
                    const dispStatus = inv.isOverdue ? 'Overdue' : inv.paymentStatus || inv.status;
                    return (
                      <button
                        key={inv.id}
                        type="button"
                        onClick={() => {
                          setProfileCustomer(null);
                          navigate(`/invoices/${inv.id}`);
                        }}
                        className="w-full px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-50 text-xs cursor-pointer text-left"
                      >
                        <div>
                          <span className="font-mono font-semibold text-[#2563EB]">{inv.documentNumber}</span>
                          <span className="text-[#64748B] ml-2">
                            {formatDate(inv.issueDate)}
                            {inv.dueDate ? ` · Due ${formatDate(inv.dueDate)}` : ''}
                          </span>
                        </div>
                        <StatusLabel status={dispStatus} />
                        <div className="text-right tabular-nums">
                          <div className="font-semibold text-[#111827]">{formatINR(inv.grandTotal)}</div>
                          {Number(inv.outstandingBalance) > 0 && (
                            <div className={`text-[11px] ${inv.isOverdue ? 'text-[#DC2626]' : 'text-[#D97706]'}`}>
                              Due: {formatINR(inv.outstandingBalance)}
                            </div>
                          )}
                        </div>
                      </button>
                    );
                  })}
                {!(profileDocs?.invoices || []).length && (
                  <div className="px-3.5 py-5 text-xs text-[#64748B]">No invoices recorded for this customer.</div>
                )}
              </div>
            )}

            {profileTab === 'quotations' && (
              <div className="border border-slate-200 rounded-lg divide-y divide-slate-100">
                {(profileDocs?.quotations || []).map((q) => (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => {
                      setProfileCustomer(null);
                      navigate(`/quotations/${q.id}`);
                    }}
                    className="w-full px-3.5 py-2.5 flex items-center justify-between gap-3 hover:bg-slate-50 text-xs cursor-pointer text-left"
                  >
                    <div>
                      <span className="font-mono font-semibold text-[#2563EB]">{q.documentNumber}</span>
                      <span className="text-[#64748B] ml-2">
                        {formatDate(q.issueDate)}
                        {q.convertedInvoiceNumber ? ` · → ${q.convertedInvoiceNumber}` : ''}
                      </span>
                    </div>
                    <StatusLabel status={q.status} />
                    <span className="font-semibold tabular-nums text-[#111827]">{formatINR(q.grandTotal)}</span>
                  </button>
                ))}
                {!(profileDocs?.quotations || []).length && (
                  <div className="px-3.5 py-5 text-xs text-[#64748B]">No quotations recorded for this customer.</div>
                )}
              </div>
            )}

            {profileTab === 'payments' && (
              <div className="border border-slate-200 rounded-lg divide-y divide-slate-100">
                {(profileDocs?.payments || []).map((p) => (
                  <div
                    key={p.id}
                    className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                  >
                    <div>
                      <button
                        type="button"
                        onClick={() => {
                          setProfileCustomer(null);
                          navigate(`/invoices/${p.invoiceId}`);
                        }}
                        className="font-mono font-semibold text-[#2563EB] hover:underline cursor-pointer"
                      >
                        {p.invoiceNumber}
                      </button>
                      <span className="text-[#64748B] ml-2">
                        {formatDate(p.paymentDate)} · {p.paymentMethod}
                        {p.referenceNumber ? ` · Ref: ${p.referenceNumber}` : ''}
                      </span>
                    </div>
                    <StatusLabel status={p.status} />
                    <span className="font-mono font-semibold tabular-nums text-[#111827]">
                      {formatINR(p.amount)}
                    </span>
                  </div>
                ))}
                {!(profileDocs?.payments || []).length && (
                  <div className="px-3.5 py-5 text-xs text-[#64748B]">No invoice payments recorded for this customer yet.</div>
                )}
              </div>
            )}

            {profileTab === 'addresses' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {(resolvedProfile.addresses || []).map((addr) => (
                  <div key={addr.id} className="p-3 border border-slate-200 rounded-lg text-xs bg-white">
                    <div className="flex items-center justify-between gap-2 font-medium text-[#111827]">
                      <span>{addr.label || addr.addressType}</span>
                      <span className="text-[11px] font-mono text-[#64748B]">
                        {addr.addressType}
                        {addr.isDefault ? ' · Default' : ''}
                      </span>
                    </div>
                    <div className="text-[#475569] mt-1">
                      {[addr.line1, addr.city, addr.state, addr.pincode].filter(Boolean).join(', ')}
                    </div>
                  </div>
                ))}
                {!(resolvedProfile.addresses || []).length && (
                  <div className="col-span-2 p-4 border border-slate-200 rounded-lg text-xs text-[#64748B]">
                    No additional addresses saved.
                  </div>
                )}
              </div>
            )}

            {canWrite && (
              <div className="flex items-center justify-between pt-2 border-t border-slate-100">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    const target = resolvedProfile;
                    setProfileCustomer(null);
                    openEdit(target);
                  }}
                >
                  <Pencil className="w-3.5 h-3.5" /> Edit Customer
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="text-[#DC2626] hover:bg-red-50"
                  disabled={permanentDeleteMutation.isPending}
                  onClick={() => permanentDeleteMutation.mutate(resolvedProfile.id)}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Delete Permanently
                </Button>
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
}
