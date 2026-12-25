import { useState } from 'react';
import { toast } from 'sonner';
import {
  ArrowUp,
  ArrowDown,
  ChevronsUp,
  ChevronsDown,
  Eye,
  EyeOff,
  Lock,
  Unlock,
  Trash2,
  Copy,
  AlertTriangle,
  Pencil,
  Upload,
} from 'lucide-react';
import { useBuilderStore } from '../../stores/useBuilderStore.js';
import {
  SYSTEM_BINDINGS,
  DESIGNER_FONT_FAMILIES,
  extractBindingTokens,
  flattenFormFields,
} from '../../../shared/templateSchema.js';
import { getPaperDimensions } from '../../../shared/paperSizes.js';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { cn } from '../../utils/cn.js';

const LINE_TYPES = new Set(['divider', 'line']);
const SHAPE_TYPES = new Set(['rectangle', 'border']);
const IMAGE_TYPES = new Set(['company_logo', 'image']);
const CODE_TYPES = new Set(['qr_code', 'barcode']);
const TABLE_TYPES = new Set(['product_table', 'repeating_table']);

export function DocumentPropertiesInspector({ readOnly = false }) {
  const {
    paperConfig,
    documentElements,
    formFields,
    bindings,
    selectedElementIds,
    activePage,
    selectElements,
    updateDocumentElement,
    deleteDocumentElement,
    reorderElementLayer,
    bringToFront,
    sendToBack,
    duplicateSelectedElements,
    deleteSelectedElements,
    alignSelectedElements,
  } = useBuilderStore();

  const [tab, setTab] = useState('properties'); // 'properties' | 'layers'
  const [editingLayerId, setEditingLayerId] = useState(null);
  const [editingLayerName, setEditingLayerName] = useState('');

  const paper = getPaperDimensions(paperConfig);
  const pageElements = documentElements.filter((e) => Number(e.page || 1) === activePage);
  const selectedId = selectedElementIds[0];
  const el = documentElements.find((e) => e.id === selectedId);
  const flatFormFields = flattenFormFields(formFields).map((x) => x.field);

  const knownTokens = new Set([
    ...SYSTEM_BINDINGS.map((b) => b.key),
    ...flatFormFields.map((f) => f.fieldId).filter(Boolean),
    ...bindings.map((b) => b.documentVariable || b.variable).filter(Boolean),
  ]);

  const elTokens = el ? extractBindingTokens(el.content || '') : [];
  const unknownTokens = elTokens.filter((t) => !knownTokens.has(t));

  const isLine = el ? LINE_TYPES.has(el.type) : false;
  const isShape = el ? SHAPE_TYPES.has(el.type) : false;
  const isImage = el ? IMAGE_TYPES.has(el.type) : false;
  const isCode = el ? CODE_TYPES.has(el.type) : false;
  const isTable = el ? TABLE_TYPES.has(el.type) : false;
  const isTextLike = Boolean(el && !isLine && !isShape && !isImage && !isCode && !isTable);

  const commitLayerRename = (layerId) => {
    const trimmed = editingLayerName.trim();
    if (trimmed) {
      updateDocumentElement(layerId, { label: trimmed });
    }
    setEditingLayerId(null);
    setEditingLayerName('');
  };

  const handleImageFileUpload = (e) => {
    const file = e.target.files?.[0];
    if (!file || !el) return;
    if (file.size > 512 * 1024) {
      toast.error('Image file must be 500 KB or smaller for embedded template storage.');
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        updateDocumentElement(el.id, {
          bindingKey: '',
          content: '',
          style: { src: reader.result },
        });
        toast.success('Image embedded into template element');
      }
    };
    reader.readAsDataURL(file);
    e.target.value = '';
  };

  return (
    <div className="flex flex-col h-full">
      <div className="p-2 border-b border-slate-100 flex items-center gap-1 bg-slate-50/70">
        <button
          type="button"
          onClick={() => setTab('properties')}
          className={cn(
            'flex-1 py-1.5 text-xs font-medium rounded-md cursor-pointer',
            tab === 'properties' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
          )}
        >
          Properties
        </button>
        <button
          type="button"
          onClick={() => setTab('layers')}
          className={cn(
            'flex-1 py-1.5 text-xs font-medium rounded-md cursor-pointer',
            tab === 'layers' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
          )}
        >
          Layers ({pageElements.length})
        </button>
      </div>

      {tab === 'layers' ? (
        <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
          {pageElements.length === 0 ? (
            <div className="p-6 text-center text-xs text-[#64748B]">
              No elements on Page {activePage}. Drag or click items from Document Elements on the left.
            </div>
          ) : (
            [...pageElements].reverse().map((layer) => {
              const isSel = selectedElementIds.includes(layer.id);
              const isEditing = editingLayerId === layer.id;
              return (
                <div
                  key={layer.id}
                  onClick={(e) => {
                    if (e.shiftKey || e.ctrlKey || e.metaKey) {
                      const exists = selectedElementIds.includes(layer.id);
                      selectElements(exists ? selectedElementIds.filter((x) => x !== layer.id) : [...selectedElementIds, layer.id]);
                    } else {
                      selectElements([layer.id]);
                    }
                  }}
                  className={cn(
                    'px-2.5 py-2 rounded-lg border text-xs flex items-center justify-between gap-2 cursor-pointer',
                    isSel ? 'border-[#2563EB] bg-[#EFF6FF]/60' : 'border-slate-200 bg-white hover:bg-slate-50',
                    layer.visible === false && 'opacity-55'
                  )}
                >
                  <div className="min-w-0 flex-1">
                    {isEditing && !readOnly ? (
                      <Input
                        autoFocus
                        value={editingLayerName}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) => setEditingLayerName(e.target.value)}
                        onBlur={() => commitLayerRename(layer.id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') commitLayerRename(layer.id);
                          if (e.key === 'Escape') {
                            setEditingLayerId(null);
                            setEditingLayerName('');
                          }
                        }}
                        className="h-6 text-xs px-1.5"
                      />
                    ) : (
                      <div
                        className="font-medium text-[#111827] truncate"
                        onDoubleClick={(e) => {
                          if (readOnly) return;
                          e.stopPropagation();
                          setEditingLayerId(layer.id);
                          setEditingLayerName(layer.label || layer.type);
                        }}
                        title="Double-click to rename"
                      >
                        {layer.label || layer.type}
                      </div>
                    )}
                    <div className="text-[10px] font-mono text-[#64748B]">
                      {layer.x}mm, {layer.y}mm · {layer.width}×{layer.height}
                    </div>
                  </div>
                  {!readOnly && (
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditingLayerId(layer.id);
                          setEditingLayerName(layer.label || layer.type);
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title="Rename Layer"
                      >
                        <Pencil className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          bringToFront(layer.id);
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title="Bring to Front"
                      >
                        <ChevronsUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          reorderElementLayer(layer.id, 'up');
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title="Bring Forward"
                      >
                        <ArrowUp className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          reorderElementLayer(layer.id, 'down');
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title="Send Backward"
                      >
                        <ArrowDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          sendToBack(layer.id);
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title="Send to Back"
                      >
                        <ChevronsDown className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          updateDocumentElement(layer.id, { locked: !layer.locked });
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title={layer.locked ? 'Unlock' : 'Lock'}
                      >
                        {layer.locked ? <Lock className="w-3.5 h-3.5 text-[#D97706]" /> : <Unlock className="w-3.5 h-3.5" />}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          updateDocumentElement(layer.id, { visible: layer.visible === false });
                        }}
                        className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                        title={layer.visible === false ? 'Show' : 'Hide'}
                      >
                        {layer.visible === false ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteDocumentElement(layer.id);
                        }}
                        className="p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                        title="Delete Element"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      ) : !el ? (
        <div className="p-5 text-center text-xs text-[#64748B]">
          Click any element on the document canvas to adjust its physical mm coordinates, typography, styling, or data bindings.
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          {/* Header with Editable Label & Quick Toggles */}
          <div className="space-y-2 pb-3 border-b border-slate-100">
            <div className="flex items-center justify-between gap-2">
              <div className="text-[11px] font-mono text-[#64748B]">{el.type}</div>
              {!readOnly && (
                <div className="flex items-center gap-0.5">
                  <button
                    type="button"
                    onClick={() => updateDocumentElement(el.id, { visible: el.visible === false })}
                    className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                    title={el.visible === false ? 'Show Element' : 'Hide Element'}
                  >
                    {el.visible === false ? <EyeOff className="w-3.5 h-3.5 text-[#D97706]" /> : <Eye className="w-3.5 h-3.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => updateDocumentElement(el.id, { locked: !el.locked })}
                    className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                    title={el.locked ? 'Unlock Element' : 'Lock Element'}
                  >
                    {el.locked ? <Lock className="w-3.5 h-3.5 text-[#D97706]" /> : <Unlock className="w-3.5 h-3.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={duplicateSelectedElements}
                    className="p-1 text-slate-500 hover:text-[#111827] hover:bg-slate-100 rounded cursor-pointer"
                    title="Duplicate (Ctrl+D)"
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={deleteSelectedElements}
                    className="p-1 text-slate-500 hover:text-[#DC2626] hover:bg-red-50 rounded cursor-pointer"
                    title="Delete"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>
            <Field label="Element Name">
              <Input
                disabled={readOnly}
                value={el.label || ''}
                onChange={(e) => updateDocumentElement(el.id, { label: e.target.value })}
                className="h-8 text-xs font-medium"
              />
            </Field>
          </div>

          {selectedElementIds.length > 1 && (
            <div className="p-2.5 bg-[#EFF6FF] text-[#2563EB] rounded-lg space-y-2">
              <div className="text-[11px] font-medium">
                {selectedElementIds.length} elements selected (editing primary element)
              </div>
              {!readOnly && (
                <div className="grid grid-cols-3 gap-1">
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('left', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Left
                  </button>
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('center', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Center
                  </button>
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('right', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Right
                  </button>
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('top', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Top
                  </button>
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('middle', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Middle
                  </button>
                  <button
                    type="button"
                    onClick={() => alignSelectedElements('bottom', paper.widthMm, paper.heightMm)}
                    className="px-2 py-1 bg-white border border-blue-200 rounded text-[11px] font-medium hover:bg-blue-50 cursor-pointer"
                  >
                    Bottom
                  </button>
                </div>
              )}
            </div>
          )}

          {/* Physical Geometry in mm */}
          <div className="space-y-2">
            <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Physical Position (mm)</div>
            <div className="grid grid-cols-2 gap-2">
              <Field label="X (mm)">
                <Input
                  type="number"
                  step="0.5"
                  min="0"
                  disabled={readOnly || el.locked}
                  value={el.x}
                  onChange={(e) => updateDocumentElement(el.id, { x: Math.max(0, Number(e.target.value)) })}
                  className="h-8 text-xs font-mono"
                />
              </Field>
              <Field label="Y (mm)">
                <Input
                  type="number"
                  step="0.5"
                  min="0"
                  disabled={readOnly || el.locked}
                  value={el.y}
                  onChange={(e) => updateDocumentElement(el.id, { y: Math.max(0, Number(e.target.value)) })}
                  className="h-8 text-xs font-mono"
                />
              </Field>
              <Field label={isLine ? 'Length (mm)' : 'Width (mm)'}>
                <Input
                  type="number"
                  step="0.5"
                  min="2"
                  disabled={readOnly || el.locked}
                  value={el.width}
                  onChange={(e) => updateDocumentElement(el.id, { width: Math.max(2, Number(e.target.value)) })}
                  className="h-8 text-xs font-mono"
                />
              </Field>
              {!isLine && (
                <Field label="Height (mm)">
                  <Input
                    type="number"
                    step="0.5"
                    min="1"
                    disabled={readOnly || el.locked}
                    value={el.height}
                    onChange={(e) => updateDocumentElement(el.id, { height: Math.max(1, Number(e.target.value)) })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
              )}
            </div>
          </div>

          {/* Image Source & Fit (for image / company_logo) */}
          {isImage && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Image Source & Fit</div>
              <Field label="Bind Image Variable">
                <Select
                  disabled={readOnly}
                  value={el.bindingKey || ''}
                  onChange={(e) => {
                    const key = e.target.value;
                    updateDocumentElement(el.id, {
                      bindingKey: key,
                      content: key ? `{{${key}}}` : el.content,
                    });
                  }}
                  className="h-8 text-xs font-mono"
                >
                  <option value="">Static Image URL / Uploaded Asset</option>
                  <option value="business_logo">{"{{business_logo}}"} — Business Logo</option>
                  <option value="authorized_signatory_signature">{"{{authorized_signatory_signature}}"} — Signatory</option>
                  {flatFormFields
                    .filter((f) => ['file_upload', 'signature_field'].includes(f.type))
                    .map((f) => (
                      <option key={f.id} value={f.fieldId}>
                        {`{{${f.fieldId}}}`} — {f.label}
                      </option>
                    ))}
                </Select>
              </Field>
              <Field label="Static Image URL">
                <Input
                  disabled={readOnly}
                  value={el.style?.src || ''}
                  placeholder="/src/assets/images/... or https://..."
                  onChange={(e) => updateDocumentElement(el.id, { style: { src: e.target.value } })}
                  className="h-8 text-xs font-mono"
                />
              </Field>
              {!readOnly && (
                <label className="w-full h-8 px-3 border border-slate-200 rounded-md flex items-center justify-center gap-1.5 text-xs font-medium text-[#111827] hover:bg-slate-50 cursor-pointer">
                  <Upload className="w-3.5 h-3.5 text-[#2563EB]" />
                  Upload Image File (PNG/JPG)
                  <input type="file" accept="image/png,image/jpeg,image/webp,image/svg+xml" onChange={handleImageFileUpload} className="hidden" />
                </label>
              )}
              <Field label="Object Fit">
                <Select
                  disabled={readOnly}
                  value={el.style?.objectFit || 'contain'}
                  onChange={(e) => updateDocumentElement(el.id, { style: { objectFit: e.target.value } })}
                  className="h-8 text-xs"
                >
                  <option value="contain">Contain (Preserve Aspect)</option>
                  <option value="cover">Cover (Fill Box)</option>
                </Select>
              </Field>
            </div>
          )}

          {/* Content & Data Binding (for text / signature / qr / barcode / repeating_table) */}
          {(isTextLike || isCode || el.type === 'repeating_table') && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Content & Data Binding</div>
              <Field label="Bind Variable">
                <Select
                  disabled={readOnly}
                  value={el.bindingKey || ''}
                  onChange={(e) => {
                    const key = e.target.value;
                    updateDocumentElement(el.id, {
                      bindingKey: key,
                      content: el.type === 'repeating_table' ? (key ? `{{${key}}}` : '') : (key ? `{{${key}}}` : el.content),
                    });
                  }}
                  className="h-8 text-xs font-mono"
                >
                  <option value="">Custom / Static Content</option>
                  {flatFormFields.length > 0 && (
                    <optgroup label="Form Fields">
                      {flatFormFields
                        .filter((f) => el.type !== 'repeating_table' || f.type === 'repeating_section')
                        .map((f) => (
                          <option key={f.id} value={f.fieldId}>
                            {`{{${f.fieldId}}}`} — {f.label}
                          </option>
                        ))}
                    </optgroup>
                  )}
                  {el.type !== 'repeating_table' && (
                    <optgroup label="System Invoice Data">
                      {SYSTEM_BINDINGS.map((b) => (
                        <option key={b.key} value={b.key}>
                          {`{{${b.key}}}`} — {b.label}
                        </option>
                      ))}
                    </optgroup>
                  )}
                </Select>
              </Field>

              {el.type !== 'repeating_table' && (
                <Field label="Text / Template Content">
                  <Textarea
                    rows={3}
                    disabled={readOnly}
                    value={el.content || ''}
                    onChange={(e) => updateDocumentElement(el.id, { content: e.target.value })}
                    className="text-xs font-mono"
                  />
                </Field>
              )}

              {unknownTokens.length > 0 && (
                <div className="p-2 bg-amber-50 border border-amber-200 rounded-lg text-[11px] text-[#D97706] flex items-start gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>Unbound token(s): {unknownTokens.map((t) => `{{${t}}}`).join(', ')}</span>
                </div>
              )}
            </div>
          )}

          {/* Line / Divider Settings */}
          {isLine && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Line Style</div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Stroke Width (pt)">
                  <Input
                    type="number"
                    min="0.5"
                    max="10"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.strokeWidth ?? 1}
                    onChange={(e) => updateDocumentElement(el.id, { style: { strokeWidth: Math.max(0.5, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <Field label="Line Pattern">
                  <Select
                    disabled={readOnly}
                    value={el.style?.strokeStyle || 'solid'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { strokeStyle: e.target.value } })}
                    className="h-8 text-xs"
                  >
                    <option value="solid">Solid</option>
                    <option value="dashed">Dashed</option>
                  </Select>
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Stroke Color">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.strokeColor || '#CBD5E1'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { strokeColor: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
                <Field label="Margin (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.margin ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { margin: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
              </div>
            </div>
          )}

          {/* Shape / Border Box Settings */}
          {isShape && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Box & Border Styling</div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Fill Color">
                  <div className="flex items-center gap-1.5">
                    <input
                      type="color"
                      disabled={readOnly}
                      value={el.style?.backgroundColor && el.style.backgroundColor !== 'transparent' ? el.style.backgroundColor : '#f8fafc'}
                      onChange={(e) => updateDocumentElement(el.id, { style: { backgroundColor: e.target.value } })}
                      className="flex-1 h-8 rounded border border-slate-200 cursor-pointer"
                    />
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => updateDocumentElement(el.id, { style: { backgroundColor: 'transparent' } })}
                        className="px-2 h-8 text-[11px] border border-slate-200 rounded hover:bg-slate-50 cursor-pointer"
                        title="Transparent Fill"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </Field>
                <Field label="Border Color">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.borderColor || '#94A3B8'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderColor: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <Field label="Border (pt)">
                  <Input
                    type="number"
                    min="0"
                    max="10"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.borderWidth ?? 1}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderWidth: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <Field label="Radius (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.borderRadius ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderRadius: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <Field label="Margin (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.margin ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { margin: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
              </div>
            </div>
          )}

          {/* Product & Repeating Table Settings */}
          {isTable && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Table Styling & Columns</div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Header Bg">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.headerBg || '#111827'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { headerBg: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
                <Field label="Header Text">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.headerColor || '#FFFFFF'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { headerColor: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Row Border">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.borderColor || '#CBD5E1'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderColor: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
                <Field label="Font Size (pt)">
                  <Input
                    type="number"
                    min="6"
                    max="18"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.fontSize ?? 9}
                    onChange={(e) => updateDocumentElement(el.id, { style: { fontSize: Number(e.target.value) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
              </div>
              <Field label="Font Family">
                <Select
                  disabled={readOnly}
                  value={el.style?.fontFamily || ''}
                  onChange={(e) => updateDocumentElement(el.id, { style: { fontFamily: e.target.value } })}
                  className="h-8 text-xs"
                >
                  <option value="">Template Default</option>
                  {DESIGNER_FONT_FAMILIES.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </Select>
              </Field>
              {el.type === 'product_table' && (
                <div className="space-y-1.5 pt-1">
                  <div className="text-[11px] font-medium text-[#475569]">Visible Columns</div>
                  <div className="grid grid-cols-2 gap-2">
                    {[
                      { key: 'showHsn', label: 'HSN / SAC', defaultVal: true },
                      { key: 'showTax', label: 'GST %', defaultVal: true },
                      { key: 'showUnit', label: 'Unit', defaultVal: true },
                      { key: 'showDiscount', label: 'Discount %', defaultVal: false },
                    ].map((col) => {
                      const checked = col.defaultVal ? el.style?.[col.key] !== false : Boolean(el.style?.[col.key]);
                      return (
                        <label key={col.key} className="inline-flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
                          <input
                            type="checkbox"
                            disabled={readOnly}
                            checked={checked}
                            onChange={(e) => updateDocumentElement(el.id, { style: { [col.key]: e.target.checked } })}
                            className="rounded border-slate-300 text-[#2563EB]"
                          />
                          {col.label}
                        </label>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Typography (Text & Signature Elements) */}
          {isTextLike && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Typography</div>
              <Field label="Font Family">
                <Select
                  disabled={readOnly}
                  value={el.style?.fontFamily || ''}
                  onChange={(e) => updateDocumentElement(el.id, { style: { fontFamily: e.target.value } })}
                  className="h-8 text-xs"
                >
                  <option value="">Template Default</option>
                  {DESIGNER_FONT_FAMILIES.map((f) => (
                    <option key={f} value={f}>{f}</option>
                  ))}
                </Select>
              </Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Font Size (pt)">
                  <Input
                    type="number"
                    min="6"
                    max="48"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.fontSize ?? 10}
                    onChange={(e) => updateDocumentElement(el.id, { style: { fontSize: Number(e.target.value) } })}
                    className="h-8 text-xs font-mono"
                  />
                </Field>
                <Field label="Font Weight">
                  <Select
                    disabled={readOnly}
                    value={el.style?.fontWeight || '400'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { fontWeight: e.target.value } })}
                    className="h-8 text-xs"
                  >
                    <option value="400">Regular (400)</option>
                    <option value="500">Medium (500)</option>
                    <option value="600">SemiBold (600)</option>
                    <option value="700">Bold (700)</option>
                  </Select>
                </Field>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Alignment">
                  <Select
                    disabled={readOnly}
                    value={el.style?.align || 'left'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { align: e.target.value } })}
                    className="h-8 text-xs"
                  >
                    <option value="left">Left</option>
                    <option value="center">Center</option>
                    <option value="right">Right</option>
                  </Select>
                </Field>
                <Field label="Text Color">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.color || '#111827'}
                    onChange={(e) => updateDocumentElement(el.id, { style: { color: e.target.value } })}
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
              </div>
            </div>
          )}

          {/* Container, Border, Padding & Margin (Text / Image / Code) */}
          {(isTextLike || isImage || isCode) && (
            <div className="space-y-2.5 pt-3 border-t border-slate-100">
              <div className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wide">Container & Spacing</div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Background">
                  <div className="flex items-center gap-1.5">
                    <input
                      type="color"
                      disabled={readOnly}
                      value={el.style?.backgroundColor && el.style.backgroundColor !== 'transparent' ? el.style.backgroundColor : '#ffffff'}
                      onChange={(e) => updateDocumentElement(el.id, { style: { backgroundColor: e.target.value } })}
                      className="flex-1 h-8 rounded border border-slate-200 cursor-pointer"
                    />
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() => updateDocumentElement(el.id, { style: { backgroundColor: 'transparent' } })}
                        className="px-2 h-8 text-[11px] border border-slate-200 rounded hover:bg-slate-50 cursor-pointer"
                        title="Transparent Background"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </Field>
                <Field label="Border Color">
                  <input
                    type="color"
                    disabled={readOnly}
                    value={el.style?.borderColor || '#CBD5E1'}
                    onChange={(e) =>
                      updateDocumentElement(el.id, {
                        style: { borderColor: e.target.value, borderWidth: el.style?.borderWidth || 1 },
                      })
                    }
                    className="w-full h-8 rounded border border-slate-200 cursor-pointer"
                  />
                </Field>
              </div>
              <div className="grid grid-cols-4 gap-1.5">
                <Field label="Bdr (pt)">
                  <Input
                    type="number"
                    min="0"
                    max="10"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.borderWidth ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderWidth: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono px-1.5"
                  />
                </Field>
                <Field label="Rad (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.borderRadius ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { borderRadius: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono px-1.5"
                  />
                </Field>
                <Field label="Pad (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.padding ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { padding: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono px-1.5"
                  />
                </Field>
                <Field label="Mgn (mm)">
                  <Input
                    type="number"
                    min="0"
                    max="20"
                    step="0.5"
                    disabled={readOnly}
                    value={el.style?.margin ?? 0}
                    onChange={(e) => updateDocumentElement(el.id, { style: { margin: Math.max(0, Number(e.target.value)) } })}
                    className="h-8 text-xs font-mono px-1.5"
                  />
                </Field>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
