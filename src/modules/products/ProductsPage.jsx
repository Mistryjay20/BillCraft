import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { Plus, Search, Pencil, Tags, Trash2, Check, X } from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import {
  PRODUCT_UNITS,
  SERVICE_UNITS,
  STANDARD_GST_RATES,
  formatINR,
  isValidHsnSac,
} from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';
import { DataTable } from '../../components/ui/DataTable.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';

const EMPTY_PRODUCT = {
  itemType: 'product',
  productName: '',
  productCode: '',
  description: '',
  hsnSac: '',
  unit: 'Nos',
  price: '',
  purchasePrice: '',
  gstRate: 18,
  category: 'General',
  taxInclusive: false,
};

export function ProductsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { activeOrgId, organizations } = useAuthStore();
  const currentOrgRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Owner';
  const canWrite = currentOrgRole !== 'Viewer';
  const canDeleteCategory = currentOrgRole === 'Owner' || currentOrgRole === 'Admin';

  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [itemTypeFilter, setItemTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('Active');
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(EMPTY_PRODUCT);
  const [formErrors, setFormErrors] = useState({});

  const [categoriesOpen, setCategoriesOpen] = useState(false);
  const [newCatName, setNewCatName] = useState('');
  const [newCatDesc, setNewCatDesc] = useState('');
  const [editingCatId, setEditingCatId] = useState(null);
  const [editingCatName, setEditingCatName] = useState('');

  const { data: settingsData } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/settings`),
    enabled: Boolean(activeOrgId),
  });

  const { data: categoriesData } = useQuery({
    queryKey: ['product-categories', activeOrgId],
    queryFn: () => apiRequest('/categories'),
    enabled: Boolean(activeOrgId),
  });

  const { data, isLoading } = useQuery({
    queryKey: ['products', activeOrgId, search, categoryFilter, itemTypeFilter, statusFilter],
    queryFn: () => {
      const includeArchived = statusFilter !== 'Active';
      const statusParam = statusFilter === 'All' ? '' : statusFilter;
      return apiRequest(
        `/products?search=${encodeURIComponent(search)}&category=${encodeURIComponent(categoryFilter)}&itemType=${encodeURIComponent(itemTypeFilter)}&includeArchived=${includeArchived}&status=${encodeURIComponent(statusParam)}`
      );
    },
    enabled: Boolean(activeOrgId),
  });

  const getDefaultProductForm = () => ({
    ...EMPTY_PRODUCT,
    gstRate: Number(settingsData?.settings?.defaultGstRate ?? 18),
    taxInclusive: Boolean(settingsData?.settings?.taxInclusiveDefault),
    category: (categoriesData?.items?.[0]?.name) || 'General',
  });

  useEffect(() => {
    if (searchParams.get('action') === 'new' && canWrite) {
      setEditing(null);
      setForm(getDefaultProductForm());
      setFormErrors({});
      setFormOpen(true);
      setSearchParams({});
    }
  }, [searchParams, setSearchParams, canWrite]);

  const validateProductForm = () => {
    const errs = {};
    if (!form.productName.trim()) errs.productName = 'Name is required.';
    if (!form.productCode.trim()) errs.productCode = 'SKU / Code is required.';
    if (form.price === '' || Number(form.price) < 0) errs.price = 'Valid selling price is required.';
    if (form.purchasePrice !== '' && Number(form.purchasePrice) < 0) {
      errs.purchasePrice = 'Purchase price cannot be negative.';
    }
    if (form.hsnSac && !isValidHsnSac(form.hsnSac)) {
      errs.hsnSac = 'HSN/SAC must be 4 to 8 numeric digits.';
    }
    setFormErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const saveMutation = useMutation({
    mutationFn: (payload) =>
      editing
        ? apiRequest(`/products/${editing.id}`, { method: 'PUT', body: payload })
        : apiRequest('/products', { method: 'POST', body: payload }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
      queryClient.invalidateQueries({ queryKey: ['product-categories'] });
      setFormOpen(false);
      setEditing(null);
      toast.success(editing ? 'Catalog item updated' : 'Catalog item added');
    },
    onError: (err) => toast.error(err.message),
  });

  const archiveMutation = useMutation({
    mutationFn: ({ id, archive }) =>
      archive
        ? apiRequest(`/products/${id}`, { method: 'DELETE' })
        : apiRequest(`/products/${id}`, { method: 'PUT', body: { isArchived: false } }),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
      toast.success(vars.archive ? 'Item archived' : 'Item restored');
    },
    onError: (err) => toast.error(err.message),
  });

  const permanentDeleteMutation = useMutation({
    mutationFn: (id) => apiRequest(`/products/${id}?permanent=true`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
      queryClient.invalidateQueries({ queryKey: ['product-categories'] });
      setFormOpen(false);
      setEditing(null);
      toast.success('Item permanently deleted');
    },
    onError: (err) => toast.error(err.message),
  });

  const createCatMutation = useMutation({
    mutationFn: () =>
      apiRequest('/categories', {
        method: 'POST',
        body: { name: newCatName.trim(), description: newCatDesc.trim() },
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['product-categories'] });
      queryClient.invalidateQueries({ queryKey: ['products'] });
      setNewCatName('');
      setNewCatDesc('');
      toast.success('Category created');
    },
    onError: (err) => toast.error(err.message),
  });

  const updateCatMutation = useMutation({
    mutationFn: ({ id, name }) =>
      apiRequest(`/categories/${id}`, { method: 'PUT', body: { name: name.trim() } }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['product-categories'] });
      queryClient.invalidateQueries({ queryKey: ['products'] });
      setEditingCatId(null);
      toast.success('Category renamed');
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteCatMutation = useMutation({
    mutationFn: (id) => apiRequest(`/categories/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['product-categories'] });
      queryClient.invalidateQueries({ queryKey: ['products'] });
      toast.success(
        res?.reassignedTo
          ? `Category deleted and items moved to ${res.reassignedTo}`
          : 'Category deleted'
      );
    },
    onError: (err) => toast.error(err.message),
  });

  const openAddModal = () => {
    setEditing(null);
    setForm(getDefaultProductForm());
    setFormErrors({});
    setFormOpen(true);
  };

  const openEdit = (row) => {
    setEditing(row);
    setForm({
      itemType: row.itemType || 'product',
      productName: row.productName || '',
      productCode: row.productCode || '',
      description: row.description || '',
      hsnSac: row.hsnSac || '',
      unit: row.unit || (row.itemType === 'service' ? 'Hrs' : 'Nos'),
      price: row.price ?? '',
      purchasePrice: row.purchasePrice ?? '',
      gstRate: row.gstRate ?? 18,
      category: row.category || 'General',
      taxInclusive: Boolean(row.taxInclusive),
    });
    setFormErrors({});
    setFormOpen(true);
  };

  const handleProductSubmit = (e) => {
    e.preventDefault();
    if (!validateProductForm()) {
      toast.error('Please fix the highlighted catalog item errors.');
      return;
    }
    const payload = {
      itemType: form.itemType,
      productName: form.productName.trim(),
      productCode: form.productCode.trim().toUpperCase(),
      description: form.description.trim(),
      hsnSac: form.hsnSac.trim(),
      unit: form.unit,
      price: Number(form.price),
      purchasePrice: form.purchasePrice === '' ? null : Number(form.purchasePrice),
      gstRate: Number(form.gstRate),
      category: (form.category || 'General').trim() || 'General',
      taxInclusive: Boolean(form.taxInclusive),
    };
    saveMutation.mutate(payload);
  };

  const categoryNames = Array.from(
    new Set([
      ...(categoriesData?.items || []).map((c) => c.name),
      ...(data?.categories || []),
      'General',
    ])
  );

  const unitOptions = Array.from(
    new Set([
      ...(form.itemType === 'service' ? SERVICE_UNITS : PRODUCT_UNITS),
      ...(form.unit ? [form.unit] : []),
    ])
  );

  const columns = [
    {
      accessorKey: 'productName',
      header: 'Product / Service',
      cell: ({ row }) => (
        <div>
          <div className="font-medium text-[#111827]">{row.original.productName}</div>
          <div className="text-xs text-[#64748B] truncate max-w-xs">
            <span className="capitalize font-medium text-[#475569]">
              {row.original.itemType || 'product'}
            </span>
            {' · '}
            {row.original.description || row.original.category}
          </div>
        </div>
      ),
    },
    {
      accessorKey: 'productCode',
      header: 'SKU / Code',
      cell: ({ row }) => <span className="font-mono text-xs text-[#334155]">{row.original.productCode}</span>,
    },
    {
      accessorKey: 'hsnSac',
      header: 'HSN / SAC',
      cell: ({ row }) => <span className="font-mono text-xs text-[#475569]">{row.original.hsnSac || '—'}</span>,
    },
    {
      accessorKey: 'category',
      header: 'Category',
      cell: ({ row }) => <span className="text-xs text-[#475569]">{row.original.category}</span>,
    },
    {
      accessorKey: 'gstRate',
      header: 'GST Rate',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="text-xs font-mono">
          <span>{row.original.gstRate}%</span>
          {row.original.taxInclusive && <span className="block text-[10px] text-[#64748B]">Incl. tax</span>}
        </div>
      ),
    },
    {
      accessorKey: 'price',
      header: 'Selling Price',
      meta: { align: 'right' },
      cell: ({ row }) => (
        <div className="tabular-nums">
          <div className="font-semibold text-[#111827]">
            {formatINR(row.original.price)}{' '}
            <span className="text-xs font-normal text-[#64748B]">/ {row.original.unit}</span>
          </div>
          {row.original.purchasePrice !== null && row.original.purchasePrice !== undefined && (
            <div className="text-[11px] text-[#64748B]">Cost: {formatINR(row.original.purchasePrice)}</div>
          )}
        </div>
      ),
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
      cell: ({ row }) =>
        canWrite ? (
          <div className="inline-flex items-center gap-1">
            <button
              type="button"
              onClick={() => openEdit(row.original)}
              className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
              title="Edit"
            >
              <Pencil className="w-4 h-4" />
            </button>
          </div>
        ) : null,
    },
  ];

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Products &amp; Services</h2>
          <p className="text-sm text-[#64748B]">
            Manage goods and service catalog, categories, HSN/SAC codes, pricing, and GST slabs.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={() => setCategoriesOpen(true)}>
            <Tags className="w-4 h-4" />
            Manage Categories
          </Button>
          {canWrite && (
            <Button onClick={openAddModal}>
              <Plus className="w-4 h-4" />
              Add Product / Service
            </Button>
          )}
        </div>
      </div>

      <Card className="p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px] max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name, SKU code, or HSN/SAC..."
          />
        </div>
        <Select
          value={itemTypeFilter}
          onChange={(e) => setItemTypeFilter(e.target.value)}
          className="w-36"
        >
          <option value="">All Items</option>
          <option value="product">Products Only</option>
          <option value="service">Services Only</option>
        </Select>
        <Select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="w-48"
        >
          <option value="">All Categories</option>
          {categoryNames.map((c) => (
            <option key={c} value={c}>{c}</option>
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
          emptyTitle="No catalog items found"
          emptyDescription="Add products or services with HSN/SAC codes and GST slabs to quickly build invoices."
          emptyAction={canWrite ? <Button onClick={openAddModal}>Add Product / Service</Button> : null}
        />
      </Card>

      {/* Add / Edit Product or Service Modal */}
      <Modal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        title={editing ? 'Edit Product / Service' : 'Add Product / Service'}
        subtitle="Historical invoices and quotations keep immutable snapshots of item pricing and tax rates."
        maxWidth="max-w-2xl"
      >
        <form onSubmit={handleProductSubmit} className="space-y-4">
          <div className="flex items-center gap-2 p-1 bg-slate-100 rounded-lg w-fit">
            {[
              { value: 'product', label: 'Goods / Product' },
              { value: 'service', label: 'Service' },
            ].map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  const defaultUnit = opt.value === 'service' ? 'Hrs' : 'Nos';
                  setForm({
                    ...form,
                    itemType: opt.value,
                    unit: editing ? form.unit : defaultUnit,
                  });
                }}
                className={`px-3 py-1.5 rounded-md text-xs font-medium cursor-pointer transition-colors ${
                  form.itemType === opt.value
                    ? 'bg-white text-[#111827] shadow-xs'
                    : 'text-[#64748B] hover:text-[#111827]'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label={form.itemType === 'service' ? 'Service Name' : 'Product Name'} required error={formErrors.productName}>
              <Input
                required
                value={form.productName}
                onChange={(e) => setForm({ ...form, productName: e.target.value })}
                placeholder={form.itemType === 'service' ? 'Service Name' : 'Product Name'}
              />
            </Field>
            <Field label="SKU / Code" required error={formErrors.productCode}>
              <Input
                required
                value={form.productCode}
                onChange={(e) => setForm({ ...form, productCode: e.target.value.toUpperCase() })}
                placeholder={form.itemType === 'service' ? 'Service Code' : 'Product Code'}
                className="font-mono uppercase"
              />
            </Field>
            <Field label="Category">
              <Select
                value={form.category}
                onChange={(e) => setForm({ ...form, category: e.target.value })}
              >
                {categoryNames.map((cat) => (
                  <option key={cat} value={cat}>{cat}</option>
                ))}
              </Select>
            </Field>
            <Field label={form.itemType === 'service' ? 'SAC Code (4–8 digits)' : 'HSN / SAC Code (4–8 digits)'} error={formErrors.hsnSac}>
              <Input
                value={form.hsnSac}
                onChange={(e) => setForm({ ...form, hsnSac: e.target.value })}
                placeholder="HSN/SAC Code"
                maxLength={8}
                className="font-mono"
              />
            </Field>
            <Field label="Selling Price (INR)" required error={formErrors.price}>
              <Input
                type="number"
                step="0.01"
                min="0"
                required
                value={form.price}
                onChange={(e) => setForm({ ...form, price: e.target.value })}
                placeholder="Price"
                className="font-mono"
              />
            </Field>
            <Field label="Purchase / Cost Price (Optional)" error={formErrors.purchasePrice}>
              <Input
                type="number"
                step="0.01"
                min="0"
                value={form.purchasePrice}
                onChange={(e) => setForm({ ...form, purchasePrice: e.target.value })}
                placeholder="Cost Price"
                className="font-mono"
              />
            </Field>
            <Field label="Unit">
              <Select
                value={form.unit}
                onChange={(e) => setForm({ ...form, unit: e.target.value })}
              >
                {unitOptions.map((u) => (
                  <option key={u} value={u}>{u}</option>
                ))}
              </Select>
            </Field>
            <Field label="GST Rate (%)">
              <Select
                value={form.gstRate}
                onChange={(e) => setForm({ ...form, gstRate: Number(e.target.value) })}
              >
                {STANDARD_GST_RATES.map((rate) => (
                  <option key={rate} value={rate}>{rate}% GST</option>
                ))}
              </Select>
            </Field>
          </div>

          <Field label="Description">
            <Textarea
              rows={2}
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder="Specification, warranty, or service scope details..."
            />
          </Field>

          <label className="inline-flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
            <input
              type="checkbox"
              checked={form.taxInclusive}
              onChange={(e) => setForm({ ...form, taxInclusive: e.target.checked })}
            />
            Selling price is GST tax-inclusive
          </label>

          <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100">
            <div>
              {editing?.isArchived && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => archiveMutation.mutate({ id: editing.id, archive: false })}
                >
                  Restore Item
                </Button>
              )}
              {editing && (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="text-[#DC2626] hover:bg-red-50"
                  disabled={permanentDeleteMutation.isPending}
                  onClick={() => permanentDeleteMutation.mutate(editing.id)}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Delete Permanently
                </Button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Button type="button" variant="secondary" onClick={() => setFormOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={saveMutation.isPending}>
                {saveMutation.isPending ? 'Saving...' : editing ? 'Save Changes' : 'Add Item'}
              </Button>
            </div>
          </div>
        </form>
      </Modal>

      {/* Product Category Management Modal */}
      <Modal
        open={categoriesOpen}
        onClose={() => {
          setCategoriesOpen(false);
          setEditingCatId(null);
        }}
        title="Product & Service Categories"
        subtitle="Create, rename, or remove categories. Removing a category safely reassigns linked items to General."
        maxWidth="max-w-xl"
      >
        <div className="space-y-4">
          {canWrite && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (newCatName.trim().length < 2) {
                  toast.error('Category name must be at least 2 characters.');
                  return;
                }
                createCatMutation.mutate();
              }}
              className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-2.5"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <Input
                  value={newCatName}
                  onChange={(e) => setNewCatName(e.target.value)}
                  placeholder="New category name (e.g. Consulting)"
                  className="h-8 text-xs bg-white"
                />
                <Input
                  value={newCatDesc}
                  onChange={(e) => setNewCatDesc(e.target.value)}
                  placeholder="Description (optional)"
                  className="h-8 text-xs bg-white"
                />
              </div>
              <div className="flex justify-end">
                <Button type="submit" size="sm" disabled={createCatMutation.isPending}>
                  <Plus className="w-3.5 h-3.5" /> Add Category
                </Button>
              </div>
            </form>
          )}

          <div className="border border-slate-200 rounded-lg divide-y divide-slate-100 max-h-80 overflow-y-auto">
            {(categoriesData?.items || []).map((cat) => (
              <div key={cat.id} className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs">
                {editingCatId === cat.id ? (
                  <div className="flex items-center gap-2 flex-1">
                    <Input
                      value={editingCatName}
                      onChange={(e) => setEditingCatName(e.target.value)}
                      className="h-7 text-xs flex-1"
                    />
                    <button
                      type="button"
                      onClick={() => updateCatMutation.mutate({ id: cat.id, name: editingCatName })}
                      className="p-1 text-[#16A34A] hover:bg-emerald-50 rounded cursor-pointer"
                      title="Save name"
                    >
                      <Check className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingCatId(null)}
                      className="p-1 text-slate-400 hover:bg-slate-100 rounded cursor-pointer"
                      title="Cancel"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                ) : (
                  <>
                    <div>
                      <div className="font-medium text-[#111827]">{cat.name}</div>
                      {cat.description && <div className="text-[#64748B]">{cat.description}</div>}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-[#64748B]">
                        {cat.productCount} item{cat.productCount === 1 ? '' : 's'}
                      </span>
                      {canWrite && (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingCatId(cat.id);
                            setEditingCatName(cat.name);
                          }}
                          className="p-1 text-slate-400 hover:text-[#111827] rounded cursor-pointer"
                          title="Rename category"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                      )}
                      {canDeleteCategory && !(cat.name.toLowerCase() === 'general' && cat.productCount > 0) && (
                        <button
                          type="button"
                          onClick={() => deleteCatMutation.mutate(cat.id)}
                          className="p-1 text-slate-400 hover:text-[#DC2626] rounded cursor-pointer"
                          title="Delete category"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </>
                )}
              </div>
            ))}
            {!(categoriesData?.items || []).length && (
              <div className="px-4 py-6 text-xs text-center text-[#64748B]">No categories created yet.</div>
            )}
          </div>
        </div>
      </Modal>
    </div>
  );
}
