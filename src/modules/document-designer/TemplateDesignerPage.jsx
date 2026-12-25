import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  ArrowLeft,
  Save,
  Undo2,
  Redo2,
  Grid,
  Magnet,
  ZoomIn,
  ZoomOut,
  Maximize2,
  FileSliders,
  LayoutTemplate,
  Link2,
  FileText,
  Download,
  SlidersHorizontal,
} from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { useBuilderStore } from '../../stores/useBuilderStore.js';
import { PAPER_PRESETS, getPaperDimensions } from '../../../shared/paperSizes.js';
import { DOCUMENT_TYPES, DESIGNER_FONT_FAMILIES, validateTemplateSchema } from '../../../shared/templateSchema.js';
import { FormDesignWorkspace } from '../form-builder/FormDesignWorkspace.jsx';
import { DocumentDesignWorkspace } from './DocumentDesignWorkspace.jsx';
import { DataBindingPanel } from './DataBindingPanel.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Input, Select, Textarea, Field } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';
import { cn } from '../../utils/cn.js';

export function TemplateDesignerPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const organizations = useAuthStore((s) => s.organizations);
  const activeRole = organizations.find((o) => o.id === activeOrgId)?.role || 'Viewer';
  const canEdit = ['Owner', 'Admin', 'Staff'].includes(activeRole);

  const {
    name,
    description,
    documentType,
    currentVersion,
    paperConfig,
    formFields,
    documentElements,
    bindings,
    styling,
    mode,
    zoom,
    showGrid,
    snapToGrid,
    past,
    future,
    isDirty,
    loadTemplate,
    setMode,
    setZoom,
    setShowGrid,
    setSnapToGrid,
    setMeta,
    setPaperConfig,
    undo,
    redo,
  } = useBuilderStore();

  const [settingsModalOpen, setSettingsModalOpen] = useState(false);
  const [draftDesc, setDraftDesc] = useState('');
  const [draftDocType, setDraftDocType] = useState('gst_invoice');
  const [draftFontFamily, setDraftFontFamily] = useState('Plus Jakarta Sans');
  const [selectedSize, setSelectedSize] = useState(paperConfig?.size || 'A4');
  const [customW, setCustomW] = useState(paperConfig?.widthMm || 210);
  const [customH, setCustomH] = useState(paperConfig?.heightMm || 297);
  const [marginTop, setMarginTop] = useState(paperConfig?.marginTopMm ?? 10);
  const [marginRight, setMarginRight] = useState(paperConfig?.marginRightMm ?? 10);
  const [marginBottom, setMarginBottom] = useState(paperConfig?.marginBottomMm ?? 10);
  const [marginLeft, setMarginLeft] = useState(paperConfig?.marginLeftMm ?? 10);

  const [pdfPreviewUrl, setPdfPreviewUrl] = useState('');
  const [pdfGenerating, setPdfGenerating] = useState(false);
  const pdfUrlRef = useRef('');

  const { data: tpl, isLoading } = useQuery({
    queryKey: ['template-detail', id],
    queryFn: () => apiRequest(`/templates/${id}`),
    enabled: Boolean(id),
  });

  const requestedVersion = searchParams.get('version');
  const { data: versionsData } = useQuery({
    queryKey: ['template-versions', id],
    queryFn: () => apiRequest(`/templates/${id}/versions`),
    enabled: Boolean(id && requestedVersion),
  });

  useEffect(() => {
    if (!tpl) return;
    if (requestedVersion && versionsData?.items) {
      const target = versionsData.items.find((v) => String(v.versionNumber) === requestedVersion);
      if (target) {
        loadTemplate({ ...tpl, ...target });
        return;
      }
    }
    loadTemplate(tpl);
  }, [tpl, versionsData, requestedVersion, loadTemplate]);

  useEffect(() => {
    return () => {
      if (pdfUrlRef.current) {
        URL.revokeObjectURL(pdfUrlRef.current);
        pdfUrlRef.current = '';
      }
    };
  }, []);

  const openSettingsModal = () => {
    const dim = getPaperDimensions(paperConfig);
    setDraftDesc(description || '');
    setDraftDocType(documentType || 'gst_invoice');
    setDraftFontFamily(styling?.fontFamily || 'Plus Jakarta Sans');
    setSelectedSize(paperConfig?.size || 'A4');
    setCustomW(dim.widthMm);
    setCustomH(dim.heightMm);
    setMarginTop(dim.marginTopMm);
    setMarginRight(dim.marginRightMm);
    setMarginBottom(dim.marginBottomMm);
    setMarginLeft(dim.marginLeftMm);
    setSettingsModalOpen(true);
  };

  const handleSizePresetChange = (nextSize) => {
    setSelectedSize(nextSize);
    const preset = PAPER_PRESETS[nextSize];
    if (preset) {
      setCustomW(preset.widthMm);
      setCustomH(preset.heightMm);
      setMarginTop(preset.marginTopMm);
      setMarginRight(preset.marginRightMm);
      setMarginBottom(preset.marginBottomMm);
      setMarginLeft(preset.marginLeftMm);
    }
  };

  const handleZoomToFit = () => {
    const paper = getPaperDimensions(paperConfig);
    const approxCanvasWidthPx = Math.max(420, window.innerWidth * 0.44);
    const naturalPx = (paper.widthMm / 25.4) * 96;
    const fit = Math.min(1.6, Math.max(0.45, Math.round((approxCanvasWidthPx / naturalPx) * 100) / 100));
    setZoom(fit);
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      if (!canEdit) {
        throw new Error('Viewers cannot modify templates.');
      }
      const check = validateTemplateSchema({
        documentType,
        paperConfig,
        formFields,
        documentElements,
        bindings,
      });
      if (check.errors.length > 0) {
        throw new Error(check.errors.join(' '));
      }
      return apiRequest(`/templates/${id}`, {
        method: 'PUT',
        body: {
          name,
          description,
          documentType,
          paperConfig,
          formFields,
          documentElements,
          bindings,
          styling,
        },
      });
    },
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['templates'] });
      queryClient.invalidateQueries({ queryKey: ['template-detail', id] });
      queryClient.invalidateQueries({ queryKey: ['template-versions', id] });
      loadTemplate(updated);
      toast.success(`Saved template as version v${updated.currentVersion}`);
    },
    onError: (err) => toast.error(err.message),
  });

  useEffect(() => {
    const onSaveKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (canEdit && !saveMutation.isPending) {
          saveMutation.mutate();
        }
      }
    };
    window.addEventListener('keydown', onSaveKey);
    return () => window.removeEventListener('keydown', onSaveKey);
  }, [canEdit, saveMutation]);

  const handlePreviewPdf = async () => {
    setPdfGenerating(true);
    try {
      const blob = await apiRequest('/templates/preview-pdf', {
        method: 'POST',
        responseType: 'blob',
        body: {
          name,
          documentType,
          paperConfig,
          formFields,
          documentElements,
          bindings,
          styling,
        },
      });
      if (pdfUrlRef.current) URL.revokeObjectURL(pdfUrlRef.current);
      const url = URL.createObjectURL(blob);
      pdfUrlRef.current = url;
      setPdfPreviewUrl(url);
    } catch (err) {
      toast.error(err.message || 'Could not render PDF preview');
    } finally {
      setPdfGenerating(false);
    }
  };

  const closePdfModal = () => {
    setPdfPreviewUrl('');
    if (pdfUrlRef.current) {
      URL.revokeObjectURL(pdfUrlRef.current);
      pdfUrlRef.current = '';
    }
  };

  if (isLoading) {
    return (
      <div className="h-[calc(100vh-112px)] flex items-center justify-center text-sm text-[#64748B]">
        Loading Visual Form & Document Designer...
      </div>
    );
  }

  return (
    <div className="-m-6 h-[calc(100vh-64px)] flex flex-col bg-white overflow-hidden">
      {/* Studio Toolbar */}
      <div className="h-14 px-4 border-b border-slate-200 bg-white flex items-center justify-between gap-3 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => navigate('/templates')}
            className="p-1.5 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded-lg cursor-pointer shrink-0"
            title="Back to Templates"
          >
            <ArrowLeft className="w-4 h-4" />
          </button>
          <Input
            disabled={!canEdit}
            value={name}
            onChange={(e) => setMeta({ name: e.target.value })}
            className="h-8 w-48 text-sm font-semibold border-transparent hover:border-slate-200 focus:border-[#2563EB]"
          />
          <span className="text-xs font-mono text-[#64748B] shrink-0">v{currentVersion}</span>
          {isDirty && canEdit && <span className="text-[11px] font-medium text-[#D97706] shrink-0">Unsaved</span>}
          {!canEdit && <span className="text-[11px] font-medium text-[#64748B] shrink-0">Read Only</span>}
        </div>

        {/* Mode Switcher */}
        <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg shrink-0">
          <button
            type="button"
            onClick={() => setMode('form')}
            className={cn(
              'px-2.5 py-1.5 text-xs font-medium rounded-md inline-flex items-center gap-1.5 cursor-pointer transition-colors whitespace-nowrap',
              mode === 'form' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
            )}
          >
            <FileSliders className="w-3.5 h-3.5" /> Form Design
          </button>
          <button
            type="button"
            onClick={() => setMode('document')}
            className={cn(
              'px-2.5 py-1.5 text-xs font-medium rounded-md inline-flex items-center gap-1.5 cursor-pointer transition-colors whitespace-nowrap',
              mode === 'document' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
            )}
          >
            <LayoutTemplate className="w-3.5 h-3.5" /> Document Design
          </button>
          <button
            type="button"
            onClick={() => setMode('bindings')}
            className={cn(
              'px-2.5 py-1.5 text-xs font-medium rounded-md inline-flex items-center gap-1.5 cursor-pointer transition-colors whitespace-nowrap',
              mode === 'bindings' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
            )}
          >
            <Link2 className="w-3.5 h-3.5" /> Bindings & Preview
          </button>
        </div>

        {/* Canvas Controls, PDF Preview & Save */}
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={openSettingsModal}
            className="h-8 px-2.5 text-xs font-medium border border-slate-200 rounded-md hover:bg-slate-50 text-[#111827] inline-flex items-center gap-1.5 cursor-pointer whitespace-nowrap"
            title="Template Settings, Paper Size & Margins"
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-slate-500" />
            {paperConfig?.size || 'A4'}
          </button>

          {mode === 'document' && (
            <>
              <button
                type="button"
                onClick={() => setShowGrid(!showGrid)}
                className={cn(
                  'h-8 w-8 rounded-md flex items-center justify-center border cursor-pointer',
                  showGrid ? 'border-[#2563EB] bg-[#EFF6FF] text-[#2563EB]' : 'border-slate-200 text-slate-500'
                )}
                title="Toggle 5mm Grid"
              >
                <Grid className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setSnapToGrid(!snapToGrid)}
                className={cn(
                  'h-8 w-8 rounded-md flex items-center justify-center border cursor-pointer',
                  snapToGrid ? 'border-[#2563EB] bg-[#EFF6FF] text-[#2563EB]' : 'border-slate-200 text-slate-500'
                )}
                title="Snap to Grid"
              >
                <Magnet className="w-3.5 h-3.5" />
              </button>
              <div className="flex items-center border border-slate-200 rounded-md h-8 px-1 gap-0.5">
                <button type="button" onClick={() => setZoom(zoom - 0.1)} className="p-1 text-slate-500 hover:text-[#111827] cursor-pointer" title="Zoom Out">
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <span className="text-xs font-mono w-9 text-center tabular-nums">{Math.round(zoom * 100)}%</span>
                <button type="button" onClick={() => setZoom(zoom + 0.1)} className="p-1 text-slate-500 hover:text-[#111827] cursor-pointer" title="Zoom In">
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
                <button type="button" onClick={handleZoomToFit} className="p-1 text-slate-500 hover:text-[#111827] cursor-pointer" title="Zoom to Fit">
                  <Maximize2 className="w-3 h-3" />
                </button>
              </div>
            </>
          )}

          {canEdit && (
            <>
              <button
                type="button"
                onClick={undo}
                disabled={past.length === 0}
                className="h-8 w-8 rounded-md border border-slate-200 flex items-center justify-center text-slate-600 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
                title="Undo (Ctrl+Z)"
              >
                <Undo2 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={redo}
                disabled={future.length === 0}
                className="h-8 w-8 rounded-md border border-slate-200 flex items-center justify-center text-slate-600 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
                title="Redo (Ctrl+Y)"
              >
                <Redo2 className="w-3.5 h-3.5" />
              </button>
            </>
          )}

          <Button size="sm" variant="secondary" onClick={handlePreviewPdf} disabled={pdfGenerating}>
            <FileText className="w-3.5 h-3.5" />
            {pdfGenerating ? 'Rendering...' : 'PDF'}
          </Button>

          {canEdit && (
            <Button size="sm" onClick={() => saveMutation.mutate()} disabled={saveMutation.isPending}>
              <Save className="w-3.5 h-3.5" />
              {saveMutation.isPending ? 'Saving...' : 'Save'}
            </Button>
          )}
        </div>
      </div>

      {/* Active Mode Workspace */}
      {mode === 'form' && <FormDesignWorkspace readOnly={!canEdit} />}
      {mode === 'document' && <DocumentDesignWorkspace readOnly={!canEdit} />}
      {mode === 'bindings' && <DataBindingPanel readOnly={!canEdit} />}

      {/* Template Settings, Paper Size & Margins Modal */}
      <Modal
        open={settingsModalOpen}
        onClose={() => setSettingsModalOpen(false)}
        title="Template Settings & Paper Margins"
        subtitle="Configure document metadata, default typography, and physical mm print dimensions."
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Document Type">
              <Select disabled={!canEdit} value={draftDocType} onChange={(e) => setDraftDocType(e.target.value)}>
                {DOCUMENT_TYPES.map((dt) => (
                  <option key={dt.id} value={dt.id}>
                    {dt.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Default Font Family">
              <Select disabled={!canEdit} value={draftFontFamily} onChange={(e) => setDraftFontFamily(e.target.value)}>
                {DESIGNER_FONT_FAMILIES.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Description">
            <Textarea
              rows={2}
              disabled={!canEdit}
              value={draftDesc}
              onChange={(e) => setDraftDesc(e.target.value)}
              placeholder="Where and how this template is intended to be used..."
            />
          </Field>
          <Field label="Paper Preset">
            <Select disabled={!canEdit} value={selectedSize} onChange={(e) => handleSizePresetChange(e.target.value)}>
              {Object.values(PAPER_PRESETS).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </Select>
          </Field>
          {selectedSize === 'CUSTOM' && (
            <div className="grid grid-cols-2 gap-3">
              <Field label="Width (mm)">
                <Input type="number" min="30" max="1000" disabled={!canEdit} value={customW} onChange={(e) => setCustomW(e.target.value)} />
              </Field>
              <Field label="Height (mm)">
                <Input type="number" min="30" max="2000" disabled={!canEdit} value={customH} onChange={(e) => setCustomH(e.target.value)} />
              </Field>
            </div>
          )}
          <div className="grid grid-cols-4 gap-2">
            <Field label="Top (mm)">
              <Input type="number" min="0" max="50" disabled={!canEdit} value={marginTop} onChange={(e) => setMarginTop(e.target.value)} className="font-mono text-xs" />
            </Field>
            <Field label="Right (mm)">
              <Input type="number" min="0" max="50" disabled={!canEdit} value={marginRight} onChange={(e) => setMarginRight(e.target.value)} className="font-mono text-xs" />
            </Field>
            <Field label="Bottom (mm)">
              <Input type="number" min="0" max="50" disabled={!canEdit} value={marginBottom} onChange={(e) => setMarginBottom(e.target.value)} className="font-mono text-xs" />
            </Field>
            <Field label="Left (mm)">
              <Input type="number" min="0" max="50" disabled={!canEdit} value={marginLeft} onChange={(e) => setMarginLeft(e.target.value)} className="font-mono text-xs" />
            </Field>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={() => setSettingsModalOpen(false)}>
              Cancel
            </Button>
            {canEdit && (
              <Button
                onClick={() => {
                  const preset = PAPER_PRESETS[selectedSize] || PAPER_PRESETS.A4;
                  const nextPaper = {
                    ...preset,
                    size: selectedSize,
                    widthMm: selectedSize === 'CUSTOM' ? Math.max(30, Number(customW) || 210) : preset.widthMm,
                    heightMm: selectedSize === 'CUSTOM' ? Math.max(30, Number(customH) || 297) : preset.heightMm,
                    marginTopMm: Math.max(0, Number(marginTop) || 0),
                    marginRightMm: Math.max(0, Number(marginRight) || 0),
                    marginBottomMm: Math.max(0, Number(marginBottom) || 0),
                    marginLeftMm: Math.max(0, Number(marginLeft) || 0),
                  };
                  setMeta({
                    description: draftDesc,
                    documentType: draftDocType,
                    styling: { ...(styling || {}), fontFamily: draftFontFamily },
                  });
                  setPaperConfig(nextPaper);
                  setSettingsModalOpen(false);
                }}
              >
                Apply Settings
              </Button>
            )}
          </div>
        </div>
      </Modal>

      {/* PDF Sample Preview Modal */}
      <Modal
        open={Boolean(pdfPreviewUrl)}
        onClose={closePdfModal}
        title={`PDF Preview · ${name}`}
        subtitle={`Rendered using exact FastAPI Playwright engine (${paperConfig?.size || 'A4'})`}
        maxWidth="max-w-5xl"
        footer={
          <>
            <Button variant="secondary" onClick={closePdfModal}>
              Close
            </Button>
            {pdfPreviewUrl && (
              <a
                href={pdfPreviewUrl}
                download={`${(name || 'template').replace(/[^a-zA-Z0-9_-]/g, '_')}-preview.pdf`}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium bg-[#111827] text-white rounded-lg hover:bg-slate-800"
              >
                <Download className="w-3.5 h-3.5" />
                Download Sample PDF
              </a>
            )}
          </>
        }
      >
        <div className="h-[70vh] bg-slate-100 rounded-lg overflow-hidden border border-slate-200">
          {pdfPreviewUrl && (
            <iframe title="Template PDF Preview" src={pdfPreviewUrl} className="w-full h-full border-0" />
          )}
        </div>
      </Modal>
    </div>
  );
}
