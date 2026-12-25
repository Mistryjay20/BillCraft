import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  Plus,
  Search,
  Copy,
  Archive,
  Trash2,
  Eye,
  Pencil,
  History,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { DOCUMENT_TYPES } from '../../../shared/templateSchema.js';
import { PAPER_PRESETS } from '../../../shared/paperSizes.js';
import { formatDate } from '../../utils/formatters.js';
import { Card } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';
import { StatusLabel } from '../../components/ui/StatusLabel.jsx';
import { DocumentPreviewRenderer } from '../../components/DocumentPreviewRenderer.jsx';

export function TemplatesPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);
  const canDelete = ['Owner', 'Admin'].includes(activeRole);

  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [docTypeFilter, setDocTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('active'); // 'active' | 'archived' | 'all'

  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [newDocType, setNewDocType] = useState('gst_invoice');
  const [newPaperSize, setNewPaperSize] = useState('A4');
  const [customW, setCustomW] = useState(210);
  const [customH, setCustomH] = useState(297);

  const [previewTpl, setPreviewTpl] = useState(null);
  const [versionsTpl, setVersionsTpl] = useState(null);
  const [deleteTargetTpl, setDeleteTargetTpl] = useState(null);

  const includeArchived = statusFilter !== 'active';

  const { data, isLoading } = useQuery({
    queryKey: ['templates', activeOrgId, search, categoryFilter, docTypeFilter, includeArchived],
    queryFn: () =>
      apiRequest(
        `/templates?search=${encodeURIComponent(search)}&category=${encodeURIComponent(categoryFilter)}&documentType=${encodeURIComponent(docTypeFilter)}&includeArchived=${includeArchived}`
      ),
    enabled: Boolean(activeOrgId),
  });

  const { data: settingsData } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/settings`),
    enabled: Boolean(activeOrgId),
  });

  const { data: versionsData } = useQuery({
    queryKey: ['template-versions', versionsTpl?.id],
    queryFn: () => apiRequest(`/templates/${versionsTpl.id}/versions`),
    enabled: Boolean(versionsTpl?.id),
  });

  const createMutation = useMutation({
    mutationFn: (payload) => apiRequest('/templates', { method: 'POST', body: payload }),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      setCreateOpen(false);
      setNewName('');
      setNewDesc('');
      toast.success('Template created. Opening Visual Designer...');
      navigate(`/templates/${created.id}/design`);
    },
    onError: (err) => toast.error(err.message),
  });

  const sampleTemplatesMutation = useMutation({
    mutationFn: () => apiRequest('/templates/seed-samples', { method: 'POST', body: {} }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      toast.success(
        result.addedCount
          ? `Added ${result.addedCount} sample template${result.addedCount === 1 ? '' : 's'}`
          : 'All sample templates are already in this organization'
      );
    },
    onError: (err) => toast.error(err.message),
  });

  const duplicateMutation = useMutation({
    mutationFn: (id) => apiRequest(`/templates/${id}/duplicate`, { method: 'POST' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      toast.success('Template duplicated');
    },
    onError: (err) => toast.error(err.message),
  });

  const archiveMutation = useMutation({
    mutationFn: ({ id, archive }) => apiRequest(`/templates/${id}`, { method: 'PUT', body: { archive } }),
    onSuccess: (_, vars) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      toast.success(vars.archive ? 'Template archived' : 'Template restored');
    },
    onError: (err) => toast.error(err.message),
  });

  const restoreVersionMutation = useMutation({
    mutationFn: ({ templateId, versionNumber }) =>
      apiRequest(`/templates/${templateId}/versions/${versionNumber}/restore`, { method: 'POST' }),
    onSuccess: (updated, vars) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      queryClient.invalidateQueries({ queryKey: ['template-detail', vars.templateId] });
      queryClient.invalidateQueries({ queryKey: ['template-versions', vars.templateId] });
      setVersionsTpl((prev) => (prev ? { ...prev, currentVersion: updated.currentVersion } : prev));
      toast.success(`Restored v${vars.versionNumber} as new version v${updated.currentVersion}`);
    },
    onError: (err) => toast.error(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id) => apiRequest(`/templates/${id}`, { method: 'DELETE' }),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      setDeleteTargetTpl(null);
      toast.success(res.archived ? res.detail : 'Template deleted');
    },
    onError: (err) => toast.error(err.message),
  });

  const handleCreateSubmit = (e) => {
    e.preventDefault();
    const preset = PAPER_PRESETS[newPaperSize] || PAPER_PRESETS.A4;
    const paperConfig =
      newPaperSize === 'CUSTOM'
        ? { ...preset, size: 'CUSTOM', widthMm: Number(customW) || 210, heightMm: Number(customH) || 297 }
        : { ...preset, size: newPaperSize };

    createMutation.mutate({
      name: newName,
      description: newDesc,
      documentType: newDocType,
      paperConfig,
      formFields: [
        {
          id: 'ff_ref',
          fieldId: 'reference_number',
          type: 'text',
          category: 'basic',
          label: 'Reference / PO Number',
          name: 'reference_number',
          placeholder: 'PO-2026-001',
          defaultValue: '',
          colSpan: 6,
          required: false,
          visible: true,
        },
      ],
      documentElements: [
        {
          id: 'el_title',
          type: 'heading',
          category: 'text',
          label: 'Document Title',
          page: 1,
          x: paperConfig.marginLeftMm || 10,
          y: 12,
          width: Math.max(40, paperConfig.widthMm - 24),
          height: 10,
          content: DOCUMENT_TYPES.find((d) => d.id === newDocType)?.label.toUpperCase() || 'INVOICE',
          style: { fontSize: 16, fontWeight: '700', color: '#2563EB', align: 'left' },
          visible: true,
        },
        {
          id: 'el_biz',
          type: 'business_name',
          category: 'business',
          label: 'Business Name',
          page: 1,
          x: paperConfig.marginLeftMm || 10,
          y: 24,
          width: Math.max(40, paperConfig.widthMm - 24),
          height: 8,
          bindingKey: 'business_name',
          content: '{{business_name}}',
          style: { fontSize: 11, fontWeight: '600', color: '#111827', align: 'left' },
          visible: true,
        },
        {
          id: 'el_tbl',
          type: 'product_table',
          category: 'financial',
          label: 'Product Line Items Table',
          page: 1,
          x: paperConfig.marginLeftMm || 10,
          y: 52,
          width: Math.max(40, paperConfig.widthMm - 24),
          height: 75,
          bindingKey: 'items_table',
          content: '{{items_table}}',
          style: { headerBg: '#111827', headerColor: '#FFFFFF', borderColor: '#CBD5E1', fontSize: 8.5, showHsn: true, showTax: true, showUnit: true },
          visible: true,
        },
        {
          id: 'el_tot',
          type: 'grand_total',
          category: 'financial',
          label: 'Grand Total',
          page: 1,
          x: paperConfig.marginLeftMm || 10,
          y: 136,
          width: Math.max(40, paperConfig.widthMm - 24),
          height: 10,
          bindingKey: 'grand_total',
          content: 'Grand Total: {{grand_total}}',
          style: { fontSize: 11, fontWeight: '700', color: '#2563EB', align: 'right' },
          visible: true,
        },
      ],
      bindings: [{ formFieldId: 'reference_number', documentVariable: 'reference_number' }],
      styling: { accentColor: '#2563EB', fontFamily: 'Plus Jakarta Sans', showGrid: true },
    });
  };

  const rawTemplates = data?.items || [];
  const templates =
    statusFilter === 'archived'
      ? rawTemplates.filter((t) => t.isArchived)
      : rawTemplates;

  const sampleBizSnapshot = { business: settingsData?.businessProfile || {} };

  return (
    <div className="space-y-5 max-w-[1400px] mx-auto">
      {/* Header & Controls */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">Template Library</h2>
          <p className="text-sm text-[#64748B]">
            Structured JSON form & document templates across A4, A5, Thermal 58mm/80mm, and custom paper sizes.
          </p>
        </div>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() => sampleTemplatesMutation.mutate()}
              disabled={sampleTemplatesMutation.isPending}
            >
              <Sparkles className="w-4 h-4" />
              {sampleTemplatesMutation.isPending ? 'Adding Samples…' : 'Add Sample Templates'}
            </Button>
            <Button onClick={() => setCreateOpen(true)}>
              <Plus className="w-4 h-4" />
              New Template
            </Button>
          </div>
        )}
      </div>

      {/* Filters */}
      <Card className="p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <Input
            className="pl-9"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search templates by name or description..."
          />
        </div>
        <Select
          value={categoryFilter}
          onChange={(e) => { setCategoryFilter(e.target.value); setDocTypeFilter(''); }}
          className="w-44"
        >
          <option value="">All Categories</option>
          <option value="invoice">Invoice</option>
          <option value="quotation">Quotation</option>
          <option value="payment_receipt">Payment Receipt</option>
          <option value="other">Other</option>
        </Select>
        <Select
          value={docTypeFilter}
          onChange={(e) => { setDocTypeFilter(e.target.value); if (e.target.value) setCategoryFilter(''); }}
          className="w-52"
        >
          <option value="">All Document Types</option>
          {DOCUMENT_TYPES.map((dt) => (
            <option key={dt.id} value={dt.id}>
              {dt.label}
            </option>
          ))}
        </Select>
        <Select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="w-40"
        >
          <option value="active">Active Only</option>
          <option value="all">All Statuses</option>
          <option value="archived">Archived Only</option>
        </Select>
      </Card>

      {/* Template Grid */}
      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {Array.from({ length: 6 }).map((_, i) => (
            <Card key={i} className="h-72 animate-pulse bg-slate-50" />
          ))}
        </div>
      ) : templates.length === 0 ? (
        <Card className="p-12 text-center">
          <p className="text-sm font-medium text-[#111827]">No templates match your filters</p>
          <p className="text-xs text-[#64748B] mt-1">Create a new visual template to start designing custom bills.</p>
          {canEdit && (
            <div className="mt-4">
              <Button onClick={() => setCreateOpen(true)}>Create Template</Button>
            </div>
          )}
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {templates.map((tpl) => {
            const typeLabel = DOCUMENT_TYPES.find((d) => d.id === tpl.documentType)?.label || tpl.documentType;
            return (
              <Card key={tpl.id} className="flex flex-col overflow-hidden">
                {/* Live Scaled Mini Preview */}
                <div
                  onClick={() => setPreviewTpl(tpl)}
                  className="h-44 bg-slate-100 border-b border-slate-200 p-3 flex items-start justify-center overflow-hidden cursor-pointer relative group"
                >
                  <div className="transform scale-[0.26] origin-top pointer-events-none">
                    <DocumentPreviewRenderer template={tpl} snapshot={sampleBizSnapshot} zoom={1} />
                  </div>
                  <div className="absolute inset-0 bg-slate-900/0 group-hover:bg-slate-900/10 transition-colors flex items-center justify-center">
                    <span className="opacity-0 group-hover:opacity-100 bg-white text-[#111827] text-xs font-medium px-3 py-1.5 rounded-lg shadow-sm inline-flex items-center gap-1.5">
                      <Eye className="w-3.5 h-3.5" /> Quick Preview
                    </span>
                  </div>
                </div>

                <div className="p-4 flex-1 flex flex-col justify-between">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-sm font-semibold text-[#111827] leading-snug">{tpl.name}</h3>
                      <StatusLabel status={tpl.isArchived ? 'Archived' : 'Active'} />
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 text-xs text-[#64748B] mt-1">
                      <span>{typeLabel}</span>
                      <span aria-hidden="true">·</span>
                      <span>{tpl.paperSize}</span>
                      <span aria-hidden="true">·</span>
                      <span className="font-mono">v{tpl.currentVersion}</span>
                      <span aria-hidden="true">·</span>
                      <span>{formatDate(tpl.updatedAt)}</span>
                    </div>
                    {tpl.description && (
                      <p className="text-xs text-[#64748B] mt-2 line-clamp-2">{tpl.description}</p>
                    )}
                  </div>

                  <div className="flex items-center justify-between gap-2 mt-4 pt-3 border-t border-slate-100">
                    <Button size="sm" onClick={() => navigate(`/templates/${tpl.id}/design`)}>
                      {canEdit ? <Pencil className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                      {canEdit ? 'Open Designer' : 'View Designer'}
                    </Button>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => setVersionsTpl(tpl)}
                        title="Version history"
                        className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
                      >
                        <History className="w-4 h-4" />
                      </button>
                      {canEdit && (
                        <>
                          <button
                            type="button"
                            onClick={() => duplicateMutation.mutate(tpl.id)}
                            title="Duplicate template"
                            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
                          >
                            <Copy className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => archiveMutation.mutate({ id: tpl.id, archive: !tpl.isArchived })}
                            title={tpl.isArchived ? 'Restore template' : 'Archive template'}
                            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-md cursor-pointer"
                          >
                            {tpl.isArchived ? <RotateCcw className="w-4 h-4" /> : <Archive className="w-4 h-4" />}
                          </button>
                        </>
                      )}
                      {canDelete && (
                        <button
                          type="button"
                          onClick={() => setDeleteTargetTpl(tpl)}
                          title="Delete template"
                          className="p-1.5 text-slate-500 hover:text-[#DC2626] hover:bg-red-50 rounded-md cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Create Template Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Document Template"
        subtitle="Configure paper dimensions and document category before launching the Visual Builder."
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          <Field label="Template Name" required>
            <Input
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Wholesale GST Invoice A4"
            />
          </Field>
          <Field label="Description">
            <Textarea
              rows={2}
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="Briefly describe where this template is used"
            />
          </Field>
          <div className="grid grid-cols-2 gap-4">
            <Field label="Document Type" required>
              <Select value={newDocType} onChange={(e) => setNewDocType(e.target.value)}>
                {DOCUMENT_TYPES.map((dt) => (
                  <option key={dt.id} value={dt.id}>
                    {dt.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Paper Size" required>
              <Select value={newPaperSize} onChange={(e) => setNewPaperSize(e.target.value)}>
                {Object.values(PAPER_PRESETS).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          {newPaperSize === 'CUSTOM' && (
            <div className="grid grid-cols-2 gap-4">
              <Field label="Width (mm)">
                <Input type="number" min="30" max="1000" value={customW} onChange={(e) => setCustomW(e.target.value)} />
              </Field>
              <Field label="Height (mm)">
                <Input type="number" min="30" max="2000" value={customH} onChange={(e) => setCustomH(e.target.value)} />
              </Field>
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? 'Creating...' : 'Create & Open Designer'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Quick Preview Modal */}
      <Modal
        open={Boolean(previewTpl)}
        onClose={() => setPreviewTpl(null)}
        title={previewTpl?.name || 'Template Preview'}
        subtitle={`Paper: ${previewTpl?.paperSize || 'A4'} · Version v${previewTpl?.currentVersion || 1}`}
        maxWidth="max-w-4xl"
        footer={
          <>
            <Button variant="secondary" onClick={() => setPreviewTpl(null)}>
              Close
            </Button>
            <Button
              onClick={() => {
                const targetId = previewTpl.id;
                setPreviewTpl(null);
                navigate(`/templates/${targetId}/design`);
              }}
            >
              {canEdit ? 'Edit in Visual Designer' : 'Open Designer'}
            </Button>
          </>
        }
      >
        <div className="bg-slate-100 p-6 rounded-lg overflow-auto max-h-[65vh]">
          {previewTpl && <DocumentPreviewRenderer template={previewTpl} snapshot={sampleBizSnapshot} zoom={0.78} />}
        </div>
      </Modal>

      {/* Version History Modal */}
      <Modal
        open={Boolean(versionsTpl)}
        onClose={() => setVersionsTpl(null)}
        title={`Version History · ${versionsTpl?.name || ''}`}
        subtitle="Templates create immutable snapshots per version so issued invoices never break."
        maxWidth="max-w-xl"
      >
        <div className="divide-y divide-slate-100">
          {(versionsData?.items || []).map((v) => {
            const isCurrent = Number(v.versionNumber) === Number(versionsTpl?.currentVersion);
            return (
              <div key={v.id} className="py-3 flex items-center justify-between gap-4">
                <div>
                  <div className="text-sm font-semibold text-[#111827] font-mono">
                    Version v{v.versionNumber} {isCurrent ? '(Current)' : ''}
                  </div>
                  <div className="text-xs text-[#64748B] mt-0.5">
                    Saved by {v.createdByName} · {formatDate(v.createdAt, 'dd MMM yyyy, HH:mm')}
                  </div>
                  <div className="text-xs text-[#64748B] mt-0.5">
                    {v.formFields?.length || 0} form fields · {v.documentElements?.length || 0} document elements
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  {canEdit && !isCurrent && (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={restoreVersionMutation.isPending}
                      onClick={() =>
                        restoreVersionMutation.mutate({
                          templateId: versionsTpl.id,
                          versionNumber: v.versionNumber,
                        })
                      }
                    >
                      <RotateCcw className="w-3.5 h-3.5" />
                      Restore
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      const targetId = versionsTpl.id;
                      setVersionsTpl(null);
                      navigate(`/templates/${targetId}/design?version=${v.versionNumber}`);
                    }}
                  >
                    Open
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      </Modal>

      {/* Safe Delete Confirmation Modal */}
      <Modal
        open={Boolean(deleteTargetTpl)}
        onClose={() => setDeleteTargetTpl(null)}
        title={`Delete "${deleteTargetTpl?.name || ''}"?`}
        subtitle="If this template has already been used to issue invoices or quotations, it will be safely archived instead of deleted."
        maxWidth="max-w-md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleteTargetTpl(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate(deleteTargetTpl.id)}
            >
              {deleteMutation.isPending ? 'Processing...' : 'Confirm Delete'}
            </Button>
          </>
        }
      >
        <p className="text-xs text-[#475569]">
          This action removes unused templates permanently, or archives templates referenced by historical bills so existing PDFs remain intact.
        </p>
      </Modal>
    </div>
  );
}
