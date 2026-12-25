import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  DndContext,
  DragOverlay,
  PointerSensor,
  useSensor,
  useSensors,
  useDraggable,
  useDroppable,
  closestCenter,
} from '@dnd-kit/core';
import {
  SortableContext,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import {
  GripVertical,
  Copy,
  Trash2,
  Plus,
  Search,
  Eye,
  Edit3,
  ChevronUp,
  ChevronDown,
  RotateCcw,
} from 'lucide-react';
import {
  buildFormDefaultValues,
  resolveBoundCustomValues,
} from '../../../shared/templateSchema.js';
import { apiRequest, uploadFormFile, uploadSignatureDataUrl } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { useBuilderStore } from '../../stores/useBuilderStore.js';
import { FORM_TOOLKIT_CATEGORIES, createFormFieldFromToolkitItem } from './formToolkit.js';
import { FormPropertiesInspector } from './FormPropertiesInspector.jsx';
import { DynamicFormRenderer, validateFormValues } from './DynamicFormRenderer.jsx';
import { cn } from '../../utils/cn.js';
import { Input } from '../../components/ui/Input.jsx';
import { Button } from '../../components/ui/Button.jsx';

const CONTAINER_TYPES = new Set(['section', 'conditional_section', 'container', 'card', 'columns', 'row']);
const CHILD_ADD_TYPES = FORM_TOOLKIT_CATEGORIES.flatMap((c) =>
  c.items
    .filter((i) => !CONTAINER_TYPES.has(i.type))
    .map((i) => ({ ...i, categoryId: c.id }))
);

function DraggableToolkitItem({ item, categoryId, onQuickAdd, readOnly }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: `toolkit:${categoryId}:${item.type}`,
    data: { source: 'toolkit', item, categoryId },
    disabled: readOnly,
  });

  return (
    <div
      ref={setNodeRef}
      className={cn(
        'flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg border border-slate-200 bg-white text-xs transition-colors',
        !readOnly && 'hover:border-[#2563EB]/50 hover:bg-[#EFF6FF]/40',
        isDragging && 'opacity-50'
      )}
    >
      <div
        {...(readOnly ? {} : attributes)}
        {...(readOnly ? {} : listeners)}
        className={cn(
          'flex items-center gap-2 flex-1 min-w-0',
          readOnly ? 'cursor-default' : 'cursor-grab active:cursor-grabbing'
        )}
      >
        <GripVertical className="w-3.5 h-3.5 text-slate-400 shrink-0" />
        <span className="font-medium text-[#111827] truncate">{item.label}</span>
      </div>
      {!readOnly && (
        <button
          type="button"
          onClick={() => onQuickAdd(item, categoryId)}
          className="p-1 text-slate-400 hover:text-[#2563EB] rounded cursor-pointer"
          title={`Add ${item.label}`}
        >
          <Plus className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
}

function getColClass(colSpan) {
  if (colSpan === 12) return 'col-span-12';
  if (colSpan === 8) return 'col-span-8';
  if (colSpan === 4) return 'col-span-4';
  if (colSpan === 3) return 'col-span-3';
  return 'col-span-6';
}

function getFieldSummaryText(field) {
  if (field.type === 'dropdown' || field.type === 'multiselect' || field.type === 'dynamic_dropdown') {
    return `Options: ${(field.options || []).join(', ') || 'None'}`;
  }
  if (field.type === 'calculated') {
    return `Formula: ${field.formula || '0'}`;
  }
  if (field.type === 'repeating_section') {
    return `${(field.itemFields || []).length} columns · ${field.minItems ?? 1}–${field.maxItems ?? 20} rows`;
  }
  if (field.type === 'file_upload') {
    return `Accept: ${field.accept || '.png,.jpg,.pdf,.csv'} · max ${field.maxSizeMb || 5} MB`;
  }
  if (field.type === 'signature_field') {
    return `Signature mode: ${field.signatureMode || 'draw'}`;
  }
  return field.placeholder || `${field.type} input`;
}

function getFieldMetadataTokens(field) {
  const tokens = [field.type];
  if (field.colSpan) tokens.push(`${field.colSpan}/12`);
  if (field.readOnly) tokens.push('Read-only');
  const rule = field.visibilityRule;
  const hasCond =
    (Array.isArray(rule?.conditions) && rule.conditions.some((c) => c?.fieldId)) ||
    Boolean(rule?.fieldId);
  if (hasCond) tokens.push('Conditional');
  return tokens;
}

function SortableFieldCard({
  field,
  isSelected,
  selectedFormFieldId,
  onSelect,
  onDuplicate,
  onDelete,
  onAddChild,
  onReorderChild,
  readOnly,
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: field.id,
    data: { source: 'canvas', field },
    disabled: readOnly,
  });
  const [childTypeToAdd, setChildTypeToAdd] = useState(CHILD_ADD_TYPES[0]?.type || 'text');

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  const isContainer = CONTAINER_TYPES.has(field.type);
  const children = Array.isArray(field.children) ? field.children : [];
  const metaTokens = getFieldMetadataTokens(field);

  return (
    <div
      ref={setNodeRef}
      style={style}
      onClick={(e) => {
        e.stopPropagation();
        onSelect(field.id);
      }}
      className={cn(
        getColClass(field.colSpan),
        'group rounded-xl border bg-white p-3.5 transition-all cursor-pointer relative',
        isSelected ? 'border-[#2563EB] ring-2 ring-[#2563EB]/15' : 'border-slate-200 hover:border-slate-300',
        field.visible === false && 'opacity-60',
        isDragging && 'opacity-40'
      )}
    >
      <div className="flex items-center justify-between gap-2 mb-1.5">
        <div className="flex items-center gap-1.5 min-w-0">
          {!readOnly && (
            <span
              {...attributes}
              {...listeners}
              className="p-1 text-slate-400 hover:text-slate-700 cursor-grab active:cursor-grabbing"
            >
              <GripVertical className="w-3.5 h-3.5" />
            </span>
          )}
          <span className="text-xs font-semibold text-[#111827] truncate">
            {field.label}
            {field.required && <span className="text-[#DC2626] ml-0.5">*</span>}
          </span>
          <span className="text-[10px] font-mono text-[#64748B] truncate">{field.fieldId}</span>
        </div>
        {!readOnly && (
          <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onDuplicate(field.id);
              }}
              className="p-1 text-slate-400 hover:text-[#111827] rounded cursor-pointer"
              title="Duplicate field"
            >
              <Copy className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onDelete(field.id);
              }}
              className="p-1 text-slate-400 hover:text-[#DC2626] rounded cursor-pointer"
              title="Delete field"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Unboxed quiet metadata */}
      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[#64748B] mb-2">
        {metaTokens.map((tok, i) => (
          <span key={tok} className="inline-flex items-center gap-1.5">
            {i > 0 && <span aria-hidden="true">·</span>}
            <span>{tok}</span>
          </span>
        ))}
      </div>

      {isContainer ? (
        <div className="bg-slate-50/70 border border-dashed border-slate-300 rounded-lg p-3 space-y-2">
          {children.length === 0 ? (
            <div className="text-[11px] text-[#64748B] text-center py-2">
              Empty {field.label}. Add child fields below.
            </div>
          ) : (
            <div className="grid grid-cols-12 gap-2">
              {children.map((child, idx) => {
                const childSelected = child.id === selectedFormFieldId;
                return (
                  <div
                    key={child.id}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelect(child.id);
                    }}
                    className={cn(
                      getColClass(child.colSpan || 6),
                      'rounded-lg border bg-white p-2.5 cursor-pointer transition-colors',
                      childSelected ? 'border-[#2563EB] ring-2 ring-[#2563EB]/15' : 'border-slate-200 hover:border-slate-300'
                    )}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-[#111827] truncate">
                          {child.label}
                          {child.required && <span className="text-[#DC2626] ml-0.5">*</span>}
                        </div>
                        <div className="text-[10px] font-mono text-[#64748B] truncate">
                          {child.fieldId} · {child.type}
                        </div>
                      </div>
                      {!readOnly && (
                        <div className="flex items-center gap-0.5 shrink-0">
                          <button
                            type="button"
                            disabled={idx === 0}
                            onClick={(e) => {
                              e.stopPropagation();
                              onReorderChild(field.id, idx, idx - 1);
                            }}
                            className="p-0.5 text-slate-400 hover:text-[#111827] disabled:opacity-25 cursor-pointer"
                            title="Move earlier"
                          >
                            <ChevronUp className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            disabled={idx === children.length - 1}
                            onClick={(e) => {
                              e.stopPropagation();
                              onReorderChild(field.id, idx, idx + 1);
                            }}
                            className="p-0.5 text-slate-400 hover:text-[#111827] disabled:opacity-25 cursor-pointer"
                            title="Move later"
                          >
                            <ChevronDown className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDuplicate(child.id);
                            }}
                            className="p-0.5 text-slate-400 hover:text-[#111827] cursor-pointer"
                            title="Duplicate"
                          >
                            <Copy className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onDelete(child.id);
                            }}
                            className="p-0.5 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                            title="Delete"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {!readOnly && (
            <div
              onClick={(e) => e.stopPropagation()}
              className="flex items-center gap-1.5 pt-1 border-t border-slate-200/70"
            >
              <select
                value={childTypeToAdd}
                onChange={(e) => setChildTypeToAdd(e.target.value)}
                className="h-7 flex-1 bg-white border border-slate-200 rounded px-2 text-[11px] text-[#111827]"
              >
                {CHILD_ADD_TYPES.map((item) => (
                  <option key={item.type} value={item.type}>
                    {item.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => {
                  const chosen = CHILD_ADD_TYPES.find((c) => c.type === childTypeToAdd) || CHILD_ADD_TYPES[0];
                  if (chosen) {
                    onAddChild(field.id, createFormFieldFromToolkitItem(chosen, chosen.categoryId));
                  }
                }}
                className="h-7 px-2.5 bg-white border border-slate-200 hover:border-[#2563EB] text-[11px] font-medium text-[#111827] rounded inline-flex items-center gap-1 cursor-pointer whitespace-nowrap"
              >
                <Plus className="w-3 h-3 text-[#2563EB]" /> Add Inside
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="text-xs text-slate-500 bg-slate-50 border border-slate-200/80 rounded-lg px-3 py-2 truncate">
          {getFieldSummaryText(field)}
        </div>
      )}
    </div>
  );
}

export function FormDesignWorkspace({ readOnly = false }) {
  const activeOrgId = useAuthStore((s) => s.activeOrgId);
  const {
    formFields,
    bindings,
    selectedFormFieldId,
    selectFormField,
    addFormField,
    addChildFormField,
    reorderFormFields,
    reorderChildFormFields,
    duplicateFormField,
    deleteFormField,
  } = useBuilderStore();

  const [toolkitSearch, setToolkitSearch] = useState('');
  const [activeDragLabel, setActiveDragLabel] = useState(null);
  const [previewTestMode, setPreviewTestMode] = useState(false);
  const [testValues, setTestValues] = useState({});
  const [testErrors, setTestErrors] = useState({});

  const { data: custData } = useQuery({
    queryKey: ['customers-active', activeOrgId],
    queryFn: () => apiRequest('/customers'),
    enabled: Boolean(activeOrgId && previewTestMode),
  });
  const { data: prodData } = useQuery({
    queryKey: ['products-active', activeOrgId],
    queryFn: () => apiRequest('/products'),
    enabled: Boolean(activeOrgId && previewTestMode),
  });

  const customers = custData?.items || [];
  const products = prodData?.items || [];

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));
  const { setNodeRef: setDropRef, isOver } = useDroppable({ id: 'form-canvas-dropzone' });

  const handleQuickAdd = (item, categoryId) => {
    if (readOnly) return;
    addFormField(createFormFieldFromToolkitItem(item, categoryId));
  };

  const handleDragStart = (event) => {
    if (readOnly) return;
    const data = event.active.data.current;
    if (data?.source === 'toolkit') {
      setActiveDragLabel(data.item.label);
    } else if (data?.source === 'canvas') {
      setActiveDragLabel(data.field.label);
    }
  };

  const handleDragEnd = (event) => {
    setActiveDragLabel(null);
    if (readOnly) return;
    const { active, over } = event;
    if (!over) return;
    const data = active.data.current;

    if (data?.source === 'toolkit') {
      const newField = createFormFieldFromToolkitItem(data.item, data.categoryId);
      const overIdx = formFields.findIndex((f) => f.id === over.id);
      addFormField(newField, overIdx >= 0 ? overIdx : -1);
      return;
    }

    if (data?.source === 'canvas' && active.id !== over.id) {
      const oldIndex = formFields.findIndex((f) => f.id === active.id);
      const newIndex = formFields.findIndex((f) => f.id === over.id);
      if (oldIndex !== -1 && newIndex !== -1) {
        reorderFormFields(oldIndex, newIndex);
      }
    }
  };

  const enterTestMode = () => {
    setTestValues((prev) => buildFormDefaultValues(formFields, prev));
    setTestErrors({});
    setPreviewTestMode(true);
  };

  const resolvedPreviewOutput = useMemo(() => {
    if (!previewTestMode) return {};
    return resolveBoundCustomValues({
      formFields,
      bindings,
      values: testValues,
      contextData: { customers, products, subtotal: 10000, discount: 0 },
    });
  }, [previewTestMode, formFields, bindings, testValues, customers, products]);

  const filteredCategories = FORM_TOOLKIT_CATEGORIES.map((cat) => ({
    ...cat,
    items: cat.items.filter((i) => i.label.toLowerCase().includes(toolkitSearch.toLowerCase())),
  })).filter((c) => c.items.length > 0);

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
    >
      <div className="flex-1 grid grid-cols-12 min-h-0 overflow-hidden bg-[#F8FAFC]">
        {/* LEFT PANEL: Component Toolkit */}
        <div className="col-span-3 border-r border-slate-200 bg-white flex flex-col min-h-0">
          <div className="p-3 border-b border-slate-100">
            <div className="text-xs font-semibold text-[#111827] mb-2">Form Component Toolkit</div>
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <Input
                value={toolkitSearch}
                onChange={(e) => setToolkitSearch(e.target.value)}
                placeholder="Search components..."
                className="h-8 pl-8 text-xs"
              />
            </div>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-4">
            {filteredCategories.map((cat) => (
              <div key={cat.id} className="space-y-1.5">
                <div className="text-[11px] font-semibold text-[#64748B] px-1">{cat.title}</div>
                <div className="space-y-1">
                  {cat.items.map((item) => (
                    <DraggableToolkitItem
                      key={item.type}
                      item={item}
                      categoryId={cat.id}
                      onQuickAdd={handleQuickAdd}
                      readOnly={readOnly}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* CENTER PANEL: Form Design Canvas */}
        <div className="col-span-6 flex flex-col min-h-0 overflow-hidden">
          <div className="px-5 py-2.5 bg-white border-b border-slate-200 flex items-center justify-between gap-2">
            <div className="text-xs text-[#64748B] tabular-nums">
              {formFields.length} top-level {formFields.length === 1 ? 'component' : 'components'} · Drag from left or reorder
            </div>
            <div className="flex items-center gap-1 p-0.5 bg-slate-100 rounded-lg shrink-0">
              <button
                type="button"
                onClick={() => setPreviewTestMode(false)}
                className={cn(
                  'px-2.5 py-1 text-xs font-medium rounded-md inline-flex items-center gap-1 cursor-pointer whitespace-nowrap',
                  !previewTestMode ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
                )}
              >
                <Edit3 className="w-3 h-3" /> Design
              </button>
              <button
                type="button"
                onClick={enterTestMode}
                className={cn(
                  'px-2.5 py-1 text-xs font-medium rounded-md inline-flex items-center gap-1 cursor-pointer whitespace-nowrap',
                  previewTestMode ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B]'
                )}
              >
                <Eye className="w-3 h-3" /> Test Form
              </button>
            </div>
          </div>

          <div
            ref={setDropRef}
            onClick={() => selectFormField(null)}
            className={cn(
              'flex-1 overflow-y-auto p-6',
              isOver && !readOnly && 'bg-[#EFF6FF]/60'
            )}
          >
            <div className="max-w-3xl mx-auto bg-white border border-slate-200 rounded-xl p-6 min-h-[420px]">
              {previewTestMode ? (
                <div className="space-y-5">
                  <div className="pb-3 border-b border-slate-100 flex items-center justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold text-[#111827]">Interactive Form Validation Test</h3>
                      <p className="text-xs text-[#64748B]">
                        Test conditional logic, repeating rows, calculated formulas, file uploads, and bindings.
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          setTestValues(buildFormDefaultValues(formFields));
                          setTestErrors({});
                        }}
                      >
                        <RotateCcw className="w-3.5 h-3.5" /> Reset
                      </Button>
                      <Button
                        size="sm"
                        onClick={() => setTestErrors(validateFormValues(formFields, testValues))}
                      >
                        Validate Form
                      </Button>
                    </div>
                  </div>
                  <DynamicFormRenderer
                    formFields={formFields}
                    values={testValues}
                    onChange={setTestValues}
                    errors={testErrors}
                    onUploadFile={uploadFormFile}
                    onUploadSignature={uploadSignatureDataUrl}
                    contextData={{ customers, products, subtotal: 10000, discount: 0 }}
                  />
                  <div className="pt-4 border-t border-slate-100">
                    <div className="text-xs font-semibold text-[#111827] mb-1.5">Resolved Output &amp; Document Variables</div>
                    <pre className="p-3 bg-slate-50 border border-slate-200 rounded-lg text-[11px] font-mono text-[#334155] overflow-x-auto max-h-48">
                      {JSON.stringify(resolvedPreviewOutput, null, 2)}
                    </pre>
                  </div>
                </div>
              ) : formFields.length === 0 ? (
                <div className="h-72 border-2 border-dashed border-slate-200 rounded-xl flex flex-col items-center justify-center text-center p-6">
                  <p className="text-sm font-medium text-[#111827]">Drop form components here</p>
                  <p className="text-xs text-[#64748B] mt-1 max-w-xs">
                    Drag inputs, dropdowns, repeating groups, or calculated fields from the left toolkit to build your custom billing form.
                  </p>
                </div>
              ) : (
                <SortableContext items={formFields.map((f) => f.id)} strategy={verticalListSortingStrategy}>
                  <div className="grid grid-cols-12 gap-3">
                    {formFields.map((field) => (
                      <SortableFieldCard
                        key={field.id}
                        field={field}
                        isSelected={field.id === selectedFormFieldId}
                        selectedFormFieldId={selectedFormFieldId}
                        onSelect={selectFormField}
                        onDuplicate={duplicateFormField}
                        onDelete={deleteFormField}
                        onAddChild={addChildFormField}
                        onReorderChild={reorderChildFormFields}
                        readOnly={readOnly}
                      />
                    ))}
                  </div>
                </SortableContext>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT PANEL: Properties Inspector */}
        <div className="col-span-3 border-l border-slate-200 bg-white flex flex-col min-h-0">
          <div className="px-4 py-3 border-b border-slate-100 text-xs font-semibold text-[#111827]">
            Field Properties Inspector
          </div>
          <div className="flex-1 overflow-y-auto">
            <FormPropertiesInspector readOnly={readOnly} />
          </div>
        </div>
      </div>

      <DragOverlay>
        {activeDragLabel ? (
          <div className="px-3 py-2 bg-[#2563EB] text-white text-xs font-medium rounded-lg shadow-lg">
            {activeDragLabel}
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  );
}
