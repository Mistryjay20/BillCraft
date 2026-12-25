import { useState } from 'react';
import { ArrowUp, ArrowDown, Plus, Trash2, AlertCircle, CheckCircle2 } from 'lucide-react';
import {
  detectCalculatedCycles,
  detectConditionalCycles,
  flattenFormFields,
  validateSafeFormula,
} from '../../../shared/templateSchema.js';
import { findFormFieldById, useBuilderStore } from '../../stores/useBuilderStore.js';
import { Field, Input, Select } from '../../components/ui/Input.jsx';

const CONDITION_OPERATORS = [
  { value: 'equals', label: 'Equals' },
  { value: 'not_equals', label: 'Not Equals' },
  { value: 'contains', label: 'Contains' },
  { value: 'not_contains', label: 'Does Not Contain' },
  { value: 'in', label: 'In List (comma-sep)' },
  { value: 'not_empty', label: 'Is Not Empty' },
  { value: 'is_empty', label: 'Is Empty' },
  { value: 'greater_than', label: 'Greater Than' },
  { value: 'less_than', label: 'Less Than' },
  { value: 'checked', label: 'Is Checked' },
  { value: 'unchecked', label: 'Is Unchecked' },
];

const NO_VALUE_OPERATORS = new Set(['not_empty', 'is_empty', 'checked', 'unchecked']);

const SUBFIELD_TYPES = [
  { value: 'text', label: 'Text' },
  { value: 'number', label: 'Number' },
  { value: 'date', label: 'Date' },
  { value: 'dropdown', label: 'Dropdown' },
  { value: 'checkbox', label: 'Checkbox' },
  { value: 'product_selector', label: 'Product Selector' },
  { value: 'customer_selector', label: 'Customer Selector' },
  { value: 'calculated', label: 'Calculated' },
];

function normalizeVisibilityRule(rule) {
  if (!rule || typeof rule !== 'object') {
    return { action: 'show', logicMode: 'and', conditions: [] };
  }
  if (Array.isArray(rule.conditions)) {
    return {
      action: rule.action === 'hide' ? 'hide' : 'show',
      logicMode: rule.logicMode === 'or' ? 'or' : 'and',
      conditions: rule.conditions,
    };
  }
  if (rule.fieldId) {
    return {
      action: rule.action === 'hide' ? 'hide' : 'show',
      logicMode: 'and',
      conditions: [{ fieldId: rule.fieldId, operator: rule.operator || 'equals', value: rule.value ?? '' }],
    };
  }
  return { action: 'show', logicMode: 'and', conditions: [] };
}

export function FormPropertiesInspector({ readOnly = false }) {
  const { formFields, selectedFormFieldId, updateFormField } = useBuilderStore();
  const [newOption, setNewOption] = useState('');
  const [depParentVal, setDepParentVal] = useState('');
  const [depMappedOpts, setDepMappedOpts] = useState('');

  const field = findFormFieldById(formFields, selectedFormFieldId);
  const flatFields = flattenFormFields(formFields).map((x) => x.field);

  if (!field) {
    return (
      <div className="p-5 text-center text-xs text-[#64748B]">
        Select a form component on the canvas to inspect and configure its properties.
      </div>
    );
  }

  const duplicateId = flatFields.some((f) => f.id !== field.id && f.fieldId === field.fieldId);

  const isLayout = ['divider', 'spacer', 'container', 'section', 'columns', 'row', 'card', 'conditional_section'].includes(field.type);
  const isPureSpacer = ['divider', 'spacer'].includes(field.type);
  const isDropdown = ['dropdown', 'multiselect', 'dynamic_dropdown', 'tabs'].includes(field.type);
  const isDependentEligible = ['dropdown', 'dynamic_dropdown'].includes(field.type);
  const isCheckbox = ['checkbox', 'switch'].includes(field.type);
  const isRadio = ['radio', 'radio_group', 'checkbox_group'].includes(field.type);
  const isDate = ['date', 'time', 'datetime'].includes(field.type);
  const isCalculated = field.type === 'calculated';
  const isFileUpload = field.type === 'file_upload';
  const isSignature = field.type === 'signature_field';
  const isRepeating = field.type === 'repeating_section';
  const isSelector = ['customer_selector', 'product_selector'].includes(field.type);
  const isTextLike = ['text', 'textarea', 'email', 'phone', 'url', 'password', 'address'].includes(field.type);
  const isNumeric = ['number', 'calculated'].includes(field.type);
  const supportsPlaceholder = isTextLike || ['number', 'dropdown', 'dynamic_dropdown', 'customer_selector', 'product_selector', 'qr_field', 'barcode_field', 'signature_field'].includes(field.type);
  const isInteractive = !isLayout;
  const supportsDefaultText = isInteractive && !isCheckbox && !isCalculated && !isFileUpload && !isSignature && !isRepeating;

  const updateValidation = (patch) => {
    if (readOnly) return;
    updateFormField(field.id, { validation: { ...(field.validation || {}), ...patch } });
  };

  const normalizedRule = normalizeVisibilityRule(field.visibilityRule);
  const updateRule = (nextRule) => {
    if (readOnly) return;
    updateFormField(field.id, { visibilityRule: nextRule });
  };

  const optionsList = Array.isArray(field.options) ? field.options : [];
  const otherFields = flatFields.filter((other) => other.id !== field.id && other.fieldId && !['divider', 'spacer'].includes(other.type));
  const formulaIdentifiers = Array.from(
    new Set([
      'subtotal',
      'discount',
      ...flatFields.filter((f) => f.id !== field.id && ['number', 'calculated'].includes(f.type) && f.fieldId).map((f) => f.fieldId),
    ])
  );
  const formulaCheck = isCalculated ? validateSafeFormula(field.formula || '', formulaIdentifiers) : null;
  const calcCycleInfo = isCalculated ? detectCalculatedCycles(formFields) : null;
  const hasFormulaCycle = Boolean(calcCycleInfo?.cycleFieldIds?.has(field.fieldId));
  const condCycleInfo = detectConditionalCycles(formFields);
  const hasCondCycle = condCycleInfo.cycles.some((c) => c.includes(field.fieldId));

  const handleAddOption = () => {
    if (readOnly) return;
    const trimmed = newOption.trim();
    if (!trimmed) return;
    updateFormField(field.id, { options: [...optionsList, trimmed] });
    setNewOption('');
  };

  const moveOption = (idx, dir) => {
    if (readOnly) return;
    const next = [...optionsList];
    const target = idx + dir;
    if (target < 0 || target >= next.length) return;
    const [moved] = next.splice(idx, 1);
    next.splice(target, 0, moved);
    updateFormField(field.id, { options: next });
  };

  const itemFields = Array.isArray(field.itemFields) ? field.itemFields : [];

  const handleAddSubField = () => {
    if (readOnly) return;
    const uid = `${Date.now().toString(36)}_${itemFields.length + 1}`;
    const subId = `col_${itemFields.length + 1}`;
    updateFormField(field.id, {
      itemFields: [
        ...itemFields,
        {
          id: `rs_${uid}`,
          fieldId: subId,
          type: 'text',
          label: `Column ${itemFields.length + 1}`,
          placeholder: '',
          colSpan: 4,
          required: false,
        },
      ],
    });
  };

  const depConfig = field.dependentOptions || { parentFieldId: '', map: {} };
  const depMapEntries = Object.entries(depConfig.map || {});

  return (
    <div className="p-4 space-y-5 text-xs">
      {/* General */}
      <div className="space-y-3">
        <div className="text-xs font-semibold text-[#111827]">General Properties</div>
        <Field label="Component Type">
          <Input value={field.type} disabled className="h-8 text-xs font-mono bg-slate-50" />
        </Field>
        <Field label="Field ID (Binding Key)" required error={duplicateId ? 'Duplicate Field ID detected' : ''}>
          <Input
            disabled={readOnly}
            value={field.fieldId}
            onChange={(e) => {
              const cleaned = e.target.value.replace(/[^a-zA-Z0-9_]/g, '_');
              updateFormField(field.id, { fieldId: cleaned, name: cleaned });
            }}
            className="h-8 text-xs font-mono"
          />
        </Field>
        {!isPureSpacer && (
          <Field label="Label">
            <Input
              disabled={readOnly}
              value={field.label || ''}
              onChange={(e) => updateFormField(field.id, { label: e.target.value })}
              className="h-8 text-xs"
            />
          </Field>
        )}
        {!isPureSpacer && (
          <Field label="Help Text / Description">
            <Input
              disabled={readOnly}
              value={field.helpText || ''}
              onChange={(e) => updateFormField(field.id, { helpText: e.target.value })}
              placeholder="Optional guidance shown below field"
              className="h-8 text-xs"
            />
          </Field>
        )}
        {supportsPlaceholder && (
          <Field label="Placeholder">
            <Input
              disabled={readOnly}
              value={field.placeholder || ''}
              onChange={(e) => updateFormField(field.id, { placeholder: e.target.value })}
              className="h-8 text-xs"
            />
          </Field>
        )}
        {supportsDefaultText && (
          <Field label="Default Value">
            {isDropdown && !field.allowMultiple && field.type !== 'multiselect' ? (
              <Select
                disabled={readOnly}
                value={String(field.defaultValue ?? '')}
                onChange={(e) => updateFormField(field.id, { defaultValue: e.target.value })}
                className="h-8 text-xs"
              >
                <option value="">None</option>
                {optionsList.map((o) => (
                  <option key={o} value={o}>
                    {o}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                disabled={readOnly}
                type={field.type === 'number' ? 'number' : field.type === 'date' ? 'date' : 'text'}
                value={Array.isArray(field.defaultValue) ? field.defaultValue.join(', ') : String(field.defaultValue ?? '')}
                onChange={(e) => {
                  const val = Array.isArray(field.defaultValue)
                    ? e.target.value.split(',').map((s) => s.trim()).filter(Boolean)
                    : e.target.value;
                  updateFormField(field.id, { defaultValue: val });
                }}
                className="h-8 text-xs"
              />
            )}
          </Field>
        )}

        <div className="flex flex-wrap items-center gap-4 pt-1">
          <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
            <input
              type="checkbox"
              disabled={readOnly}
              checked={field.visible !== false}
              onChange={(e) => updateFormField(field.id, { visible: e.target.checked })}
            />
            Visible
          </label>
          {isInteractive && !isCalculated && (
            <>
              <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                <input
                  type="checkbox"
                  disabled={readOnly}
                  checked={Boolean(field.required)}
                  onChange={(e) => updateFormField(field.id, { required: e.target.checked })}
                />
                Required
              </label>
              <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                <input
                  type="checkbox"
                  disabled={readOnly}
                  checked={Boolean(field.readOnly)}
                  onChange={(e) => updateFormField(field.id, { readOnly: e.target.checked })}
                />
                Read-Only
              </label>
            </>
          )}
        </div>
      </div>

      {/* Layout Grid Width */}
      {!isPureSpacer && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Layout</div>
          <Field label="Column Width">
            <Select
              disabled={readOnly}
              value={field.colSpan || 6}
              onChange={(e) => updateFormField(field.id, { colSpan: Number(e.target.value) })}
              className="h-8 text-xs"
            >
              <option value={12}>Full Width (12/12)</option>
              <option value={8}>Two-Thirds (8/12)</option>
              <option value={6}>Half Width (6/12)</option>
              <option value={4}>One-Third (4/12)</option>
              <option value={3}>Quarter (3/12)</option>
            </Select>
          </Field>
          {isSelector && (
            <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
              <input
                type="checkbox"
                disabled={readOnly}
                checked={field.searchable !== false}
                onChange={(e) => updateFormField(field.id, { searchable: e.target.checked })}
              />
              Enable Searchable Lookup
            </label>
          )}
        </div>
      )}

      {/* Dropdown / Radio Options */}
      {(isDropdown || isRadio) && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">
            {isRadio ? 'Choice Options' : 'Dropdown Options'}
          </div>
          {isDropdown && field.type !== 'tabs' && (
            <div className="flex flex-wrap gap-4">
              <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                <input
                  type="checkbox"
                  disabled={readOnly}
                  checked={Boolean(field.allowMultiple || field.type === 'multiselect')}
                  onChange={(e) => updateFormField(field.id, { allowMultiple: e.target.checked })}
                />
                Allow multiple
              </label>
              <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                <input
                  type="checkbox"
                  disabled={readOnly}
                  checked={Boolean(field.searchable)}
                  onChange={(e) => updateFormField(field.id, { searchable: e.target.checked })}
                />
                Searchable
              </label>
            </div>
          )}
          <div className="space-y-1.5">
            {optionsList.map((opt, idx) => (
              <div key={idx} className="flex items-center gap-1">
                <Input
                  disabled={readOnly}
                  value={opt}
                  onChange={(e) => {
                    const next = [...optionsList];
                    next[idx] = e.target.value;
                    updateFormField(field.id, { options: next });
                  }}
                  className="h-7 text-xs"
                />
                {!readOnly && (
                  <>
                    <button
                      type="button"
                      onClick={() => moveOption(idx, -1)}
                      className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                    >
                      <ArrowUp className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => moveOption(idx, 1)}
                      className="p-1 text-slate-400 hover:text-slate-700 cursor-pointer"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => updateFormField(field.id, { options: optionsList.filter((_, i) => i !== idx) })}
                      className="p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </>
                )}
              </div>
            ))}
          </div>
          {!readOnly && (
            <div className="flex items-center gap-1.5">
              <Input
                value={newOption}
                onChange={(e) => setNewOption(e.target.value)}
                placeholder="New option..."
                className="h-7 text-xs"
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    handleAddOption();
                  }
                }}
              />
              <button
                type="button"
                onClick={handleAddOption}
                className="h-7 px-2.5 bg-slate-900 text-white rounded-md text-xs inline-flex items-center gap-1 cursor-pointer shrink-0"
              >
                <Plus className="w-3 h-3" /> Add
              </button>
            </div>
          )}

          {isDependentEligible && (
            <div className="pt-2 space-y-2 border-t border-slate-100">
              <Field label="Dependent Parent Field (Optional)">
                <Select
                  disabled={readOnly}
                  value={depConfig.parentFieldId || ''}
                  onChange={(e) =>
                    updateFormField(field.id, {
                      dependentOptions: { ...depConfig, parentFieldId: e.target.value },
                    })
                  }
                  className="h-8 text-xs"
                >
                  <option value="">Independent Options</option>
                  {otherFields.map((other) => (
                    <option key={other.id} value={other.fieldId}>
                      {other.label} ({other.fieldId})
                    </option>
                  ))}
                </Select>
              </Field>
              {depConfig.parentFieldId && (
                <div className="space-y-1.5">
                  {depMapEntries.map(([k, vals]) => (
                    <div key={k} className="flex items-center justify-between gap-2 bg-slate-50 border border-slate-200 rounded px-2 py-1">
                      <div className="min-w-0 truncate">
                        <span className="font-medium text-[#111827]">{k}</span>
                        <span className="text-[#64748B]"> → {(vals || []).join(', ')}</span>
                      </div>
                      {!readOnly && (
                        <button
                          type="button"
                          onClick={() => {
                            const nextMap = { ...(depConfig.map || {}) };
                            delete nextMap[k];
                            updateFormField(field.id, { dependentOptions: { ...depConfig, map: nextMap } });
                          }}
                          className="text-slate-400 hover:text-[#DC2626] cursor-pointer"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  ))}
                  {!readOnly && (
                    <div className="grid grid-cols-12 gap-1">
                      <Input
                        value={depParentVal}
                        onChange={(e) => setDepParentVal(e.target.value)}
                        placeholder="Parent val"
                        className="col-span-4 h-7 text-[11px]"
                      />
                      <Input
                        value={depMappedOpts}
                        onChange={(e) => setDepMappedOpts(e.target.value)}
                        placeholder="Opt A, Opt B"
                        className="col-span-6 h-7 text-[11px]"
                      />
                      <button
                        type="button"
                        onClick={() => {
                          const pKey = depParentVal.trim();
                          const list = depMappedOpts.split(',').map((s) => s.trim()).filter(Boolean);
                          if (!pKey || list.length === 0) return;
                          updateFormField(field.id, {
                            dependentOptions: {
                              ...depConfig,
                              map: { ...(depConfig.map || {}), [pKey]: list },
                            },
                          });
                          setDepParentVal('');
                          setDepMappedOpts('');
                        }}
                        className="col-span-2 h-7 bg-slate-900 text-white rounded text-[11px] font-medium cursor-pointer"
                      >
                        Set
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Checkbox / Switch Specific */}
      {isCheckbox && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Toggle / Checkbox</div>
          <Field label="Checkbox Inline Label">
            <Input
              disabled={readOnly}
              value={field.checkboxLabel || ''}
              onChange={(e) => updateFormField(field.id, { checkboxLabel: e.target.value })}
              className="h-8 text-xs"
            />
          </Field>
          <Field label="Document Output When Checked">
            <Input
              disabled={readOnly}
              value={field.checkedValue || 'Yes'}
              onChange={(e) => updateFormField(field.id, { checkedValue: e.target.value })}
              className="h-8 text-xs"
            />
          </Field>
          <label className="inline-flex items-center gap-2 text-xs text-[#111827] cursor-pointer">
            <input
              type="checkbox"
              disabled={readOnly}
              checked={Boolean(field.defaultValue)}
              onChange={(e) => updateFormField(field.id, { defaultValue: e.target.checked })}
            />
            Default Checked
          </label>
        </div>
      )}

      {/* Date Specific */}
      {isDate && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Date &amp; Time Rules</div>
          <Field label="Display Format">
            <Select
              disabled={readOnly}
              value={field.dateFormat || 'yyyy-MM-dd'}
              onChange={(e) => updateFormField(field.id, { dateFormat: e.target.value })}
              className="h-8 text-xs"
            >
              <option value="yyyy-MM-dd">YYYY-MM-DD</option>
              <option value="dd-MM-yyyy">DD-MM-YYYY</option>
              <option value="dd MMM yyyy">DD MMM YYYY</option>
            </Select>
          </Field>
          {field.type === 'date' && (
            <div className="grid grid-cols-2 gap-2">
              <Field label="Min Date">
                <Input disabled={readOnly} type="date" value={field.minDate || ''} onChange={(e) => updateFormField(field.id, { minDate: e.target.value })} className="h-8 text-xs" />
              </Field>
              <Field label="Max Date">
                <Input disabled={readOnly} type="date" value={field.maxDate || ''} onChange={(e) => updateFormField(field.id, { maxDate: e.target.value })} className="h-8 text-xs" />
              </Field>
            </div>
          )}
        </div>
      )}

      {/* File Upload Settings */}
      {isFileUpload && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">File Upload Constraints</div>
          <Field label="Allowed Extensions">
            <Input
              disabled={readOnly}
              value={field.accept || '.png,.jpg,.jpeg,.webp,.pdf,.csv,.txt'}
              onChange={(e) => updateFormField(field.id, { accept: e.target.value })}
              className="h-8 text-xs font-mono"
            />
          </Field>
          <Field label="Max File Size (MB)">
            <Input
              disabled={readOnly}
              type="number"
              min="1"
              max="5"
              value={field.maxSizeMb ?? 5}
              onChange={(e) => updateFormField(field.id, { maxSizeMb: Math.min(5, Math.max(1, Number(e.target.value) || 1)) })}
              className="h-8 text-xs font-mono tabular-nums"
            />
          </Field>
        </div>
      )}

      {/* Signature Settings */}
      {isSignature && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Signature Pad Mode</div>
          <Field label="Input Mode">
            <Select
              disabled={readOnly}
              value={field.signatureMode || 'draw'}
              onChange={(e) => updateFormField(field.id, { signatureMode: e.target.value })}
              className="h-8 text-xs"
            >
              <option value="draw">Draw Signature Canvas</option>
              <option value="type">Typed Signatory Name</option>
              <option value="both">Draw or Type (User Choice)</option>
            </Select>
          </Field>
        </div>
      )}

      {/* Repeating Group Editor */}
      {isRepeating && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold text-[#111827]">Repeating Group Configuration</div>
            {!readOnly && (
              <button
                type="button"
                onClick={handleAddSubField}
                className="text-[11px] font-medium text-[#2563EB] hover:underline inline-flex items-center gap-0.5 cursor-pointer"
              >
                <Plus className="w-3 h-3" /> Add Column
              </button>
            )}
          </div>
          <Field label="Add Row Button Label">
            <Input
              disabled={readOnly}
              value={field.addButtonLabel || 'Add Entry'}
              onChange={(e) => updateFormField(field.id, { addButtonLabel: e.target.value })}
              className="h-8 text-xs"
            />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Min Rows">
              <Input
                disabled={readOnly}
                type="number"
                min="0"
                max="50"
                value={field.minItems ?? 1}
                onChange={(e) => updateFormField(field.id, { minItems: Math.max(0, Number(e.target.value) || 0) })}
                className="h-8 text-xs font-mono tabular-nums"
              />
            </Field>
            <Field label="Max Rows">
              <Input
                disabled={readOnly}
                type="number"
                min="1"
                max="50"
                value={field.maxItems ?? 20}
                onChange={(e) => updateFormField(field.id, { maxItems: Math.max(1, Number(e.target.value) || 1) })}
                className="h-8 text-xs font-mono tabular-nums"
              />
            </Field>
          </div>
          <div className="space-y-2">
            <div className="text-[11px] font-medium text-[#64748B]">Row Sub-Fields ({itemFields.length})</div>
            {itemFields.map((sub, idx) => (
              <div key={sub.id || idx} className="p-2.5 border border-slate-200 rounded-lg bg-slate-50/70 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <Input
                    disabled={readOnly}
                    value={sub.label || ''}
                    placeholder="Column Label"
                    onChange={(e) => {
                      const next = [...itemFields];
                      next[idx] = { ...sub, label: e.target.value };
                      updateFormField(field.id, { itemFields: next });
                    }}
                    className="h-7 text-xs font-medium"
                  />
                  {!readOnly && (
                    <button
                      type="button"
                      disabled={itemFields.length <= 1}
                      onClick={() => updateFormField(field.id, { itemFields: itemFields.filter((_, i) => i !== idx) })}
                      className="p-1 text-slate-400 hover:text-[#DC2626] disabled:opacity-30 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-12 gap-1.5">
                  <Input
                    disabled={readOnly}
                    value={sub.fieldId || ''}
                    placeholder="field_id"
                    onChange={(e) => {
                      const cleaned = e.target.value.replace(/[^a-zA-Z0-9_]/g, '_');
                      const next = [...itemFields];
                      next[idx] = { ...sub, fieldId: cleaned };
                      updateFormField(field.id, { itemFields: next });
                    }}
                    className="col-span-5 h-7 text-[11px] font-mono"
                  />
                  <Select
                    disabled={readOnly}
                    value={sub.type || 'text'}
                    onChange={(e) => {
                      const next = [...itemFields];
                      next[idx] = { ...sub, type: e.target.value };
                      updateFormField(field.id, { itemFields: next });
                    }}
                    className="col-span-5 h-7 text-[11px]"
                  >
                    {SUBFIELD_TYPES.map((st) => (
                      <option key={st.value} value={st.value}>
                        {st.label}
                      </option>
                    ))}
                  </Select>
                  <Select
                    disabled={readOnly}
                    value={sub.colSpan || 4}
                    onChange={(e) => {
                      const next = [...itemFields];
                      next[idx] = { ...sub, colSpan: Number(e.target.value) };
                      updateFormField(field.id, { itemFields: next });
                    }}
                    className="col-span-2 h-7 text-[11px]"
                  >
                    <option value={1}>1</option>
                    <option value={2}>2</option>
                    <option value={3}>3</option>
                    <option value={4}>4</option>
                    <option value={6}>6</option>
                    <option value={12}>12</option>
                  </Select>
                </div>
                {sub.type === 'calculated' && (
                  <Input
                    disabled={readOnly}
                    value={sub.formula || ''}
                    placeholder="Row formula (e.g. quantity * unit_price)"
                    onChange={(e) => {
                      const next = [...itemFields];
                      next[idx] = { ...sub, formula: e.target.value };
                      updateFormField(field.id, { itemFields: next });
                    }}
                    className="h-7 text-[11px] font-mono"
                  />
                )}
                <label className="inline-flex items-center gap-1.5 text-[11px] text-[#475569] cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={readOnly}
                    checked={Boolean(sub.required)}
                    onChange={(e) => {
                      const next = [...itemFields];
                      next[idx] = { ...sub, required: e.target.checked };
                      updateFormField(field.id, { itemFields: next });
                    }}
                  />
                  Required column
                </label>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Calculated Safe Formula */}
      {isCalculated && (
        <div className="space-y-2.5 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Safe Arithmetic Formula</div>
          <Field label="Formula (+, -, *, /, parentheses)">
            <Input
              disabled={readOnly}
              value={field.formula || ''}
              onChange={(e) => updateFormField(field.id, { formula: e.target.value })}
              placeholder="e.g. subtotal * 0.05"
              className="h-8 text-xs font-mono"
            />
          </Field>
          <div className="flex flex-wrap gap-1">
            {formulaIdentifiers.map((ident) => (
              <button
                key={ident}
                type="button"
                disabled={readOnly}
                onClick={() => updateFormField(field.id, { formula: field.formula ? `${field.formula} ${ident}` : ident })}
                className="px-1.5 py-0.5 text-[10px] font-mono bg-slate-100 hover:bg-slate-200 text-[#111827] rounded border border-slate-200 cursor-pointer"
              >
                {ident}
              </button>
            ))}
          </div>
          {hasFormulaCycle ? (
            <div className="text-[11px] text-[#DC2626] flex items-start gap-1">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              Circular dependency detected in formula graph.
            </div>
          ) : formulaCheck && !formulaCheck.valid ? (
            <div className="text-[11px] text-[#DC2626] flex items-start gap-1">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              {formulaCheck.error}
            </div>
          ) : formulaCheck?.unknownIdentifiers?.length > 0 ? (
            <div className="text-[11px] text-[#D97706] flex items-start gap-1">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              Unknown references: {formulaCheck.unknownIdentifiers.join(', ')}
            </div>
          ) : (
            <div className="text-[11px] text-[#16A34A] flex items-center gap-1">
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              Decimal-safe AST formula valid.
            </div>
          )}
        </div>
      )}

      {/* Validation Rules */}
      {isInteractive && !isCalculated && !isCheckbox && !isFileUpload && !isSignature && !isRepeating && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="text-xs font-semibold text-[#111827]">Validation Rules</div>
          {isNumeric && (
            <div className="grid grid-cols-2 gap-2">
              <Field label="Min Value">
                <Input
                  disabled={readOnly}
                  type="number"
                  value={field.validation?.min ?? ''}
                  onChange={(e) => updateValidation({ min: e.target.value })}
                  className="h-8 text-xs font-mono tabular-nums"
                />
              </Field>
              <Field label="Max Value">
                <Input
                  disabled={readOnly}
                  type="number"
                  value={field.validation?.max ?? ''}
                  onChange={(e) => updateValidation({ max: e.target.value })}
                  className="h-8 text-xs font-mono tabular-nums"
                />
              </Field>
            </div>
          )}
          {isTextLike && (
            <>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Min Length">
                  <Input
                    disabled={readOnly}
                    type="number"
                    value={field.validation?.minLength ?? ''}
                    onChange={(e) => updateValidation({ minLength: e.target.value })}
                    className="h-8 text-xs font-mono tabular-nums"
                  />
                </Field>
                <Field label="Max Length">
                  <Input
                    disabled={readOnly}
                    type="number"
                    value={field.validation?.maxLength ?? ''}
                    onChange={(e) => updateValidation({ maxLength: e.target.value })}
                    className="h-8 text-xs font-mono tabular-nums"
                  />
                </Field>
              </div>
              <Field label="Regex Pattern (Optional)">
                <Input
                  disabled={readOnly}
                  value={field.validation?.pattern || ''}
                  onChange={(e) => updateValidation({ pattern: e.target.value })}
                  placeholder="e.g. ^[A-Z0-9-]+$"
                  className="h-8 text-xs font-mono"
                />
              </Field>
            </>
          )}
          <Field label="Custom Validation Message">
            <Input
              disabled={readOnly}
              value={field.validation?.customMessage || ''}
              onChange={(e) => updateValidation({ customMessage: e.target.value })}
              placeholder="Please enter a valid value"
              className="h-8 text-xs"
            />
          </Field>
        </div>
      )}

      {/* Compound Conditional Visibility */}
      {!isPureSpacer && (
        <div className="space-y-3 pt-4 border-t border-slate-100">
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold text-[#111827]">Conditional Visibility</div>
            {!readOnly && (
              <button
                type="button"
                onClick={() =>
                  updateRule({
                    ...normalizedRule,
                    conditions: [...normalizedRule.conditions, { fieldId: otherFields[0]?.fieldId || '', operator: 'equals', value: '' }],
                  })
                }
                className="text-[11px] font-medium text-[#2563EB] hover:underline inline-flex items-center gap-0.5 cursor-pointer"
              >
                <Plus className="w-3 h-3" /> Add Rule
              </button>
            )}
          </div>

          {hasCondCycle && (
            <div className="text-[11px] text-[#DC2626] flex items-start gap-1">
              <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              Circular conditional visibility rule detected.
            </div>
          )}

          {normalizedRule.conditions.length === 0 ? (
            <div className="text-[11px] text-[#64748B]">Always visible unless conditions are added.</div>
          ) : (
            <div className="space-y-2.5">
              <div className="grid grid-cols-2 gap-2">
                <Field label="Action">
                  <Select
                    disabled={readOnly}
                    value={normalizedRule.action}
                    onChange={(e) => updateRule({ ...normalizedRule, action: e.target.value })}
                    className="h-8 text-xs"
                  >
                    <option value="show">Show when matched</option>
                    <option value="hide">Hide when matched</option>
                  </Select>
                </Field>
                <Field label="Match Logic">
                  <Select
                    disabled={readOnly}
                    value={normalizedRule.logicMode}
                    onChange={(e) => updateRule({ ...normalizedRule, logicMode: e.target.value })}
                    className="h-8 text-xs"
                  >
                    <option value="and">All conditions (AND)</option>
                    <option value="or">Any condition (OR)</option>
                  </Select>
                </Field>
              </div>

              {normalizedRule.conditions.map((cond, idx) => (
                <div key={idx} className="p-2.5 border border-slate-200 rounded-lg bg-slate-50/70 space-y-2">
                  <div className="flex items-center gap-1.5">
                    <Select
                      disabled={readOnly}
                      value={cond.fieldId || ''}
                      onChange={(e) => {
                        const next = [...normalizedRule.conditions];
                        next[idx] = { ...cond, fieldId: e.target.value };
                        updateRule({ ...normalizedRule, conditions: next });
                      }}
                      className="h-7 text-xs flex-1"
                    >
                      <option value="">Select target field...</option>
                      {otherFields.map((other) => (
                        <option key={other.id} value={other.fieldId}>
                          {other.label} ({other.fieldId})
                        </option>
                      ))}
                    </Select>
                    {!readOnly && (
                      <button
                        type="button"
                        onClick={() =>
                          updateRule({
                            ...normalizedRule,
                            conditions: normalizedRule.conditions.filter((_, i) => i !== idx),
                          })
                        }
                        className="p-1 text-slate-400 hover:text-[#DC2626] cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-1.5">
                    <Select
                      disabled={readOnly}
                      value={cond.operator || 'equals'}
                      onChange={(e) => {
                        const next = [...normalizedRule.conditions];
                        next[idx] = { ...cond, operator: e.target.value };
                        updateRule({ ...normalizedRule, conditions: next });
                      }}
                      className="h-7 text-xs"
                    >
                      {CONDITION_OPERATORS.map((op) => (
                        <option key={op.value} value={op.value}>
                          {op.label}
                        </option>
                      ))}
                    </Select>
                    {!NO_VALUE_OPERATORS.has(cond.operator) && (
                      <Input
                        disabled={readOnly}
                        value={cond.value ?? ''}
                        onChange={(e) => {
                          const next = [...normalizedRule.conditions];
                          next[idx] = { ...cond, value: e.target.value };
                          updateRule({ ...normalizedRule, conditions: next });
                        }}
                        placeholder="Compare value..."
                        className="h-7 text-xs"
                      />
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
