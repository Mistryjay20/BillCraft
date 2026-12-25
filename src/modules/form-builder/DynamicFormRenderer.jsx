import { useMemo, useState } from 'react';
import { Loader2, Paperclip, Plus, Trash2, X } from 'lucide-react';
import {
  buildRepeatingRowDefaults,
  evaluateAllCalculatedFields,
  evaluateVisibilityRule,
  formatFileSize,
  isFileReferenceValue,
  LAYOUT_ONLY_FIELD_TYPES,
  resolveDependentOptions,
} from '../../../shared/templateSchema.js';
import { uploadFormFile, uploadSignatureDataUrl } from '../../services/api.js';
import { AuthStorageImage } from '../../components/ui/AuthStorageImage.jsx';
import { Field, Input, Select, Textarea } from '../../components/ui/Input.jsx';
import { SearchableSelect } from '../../components/ui/SearchableSelect.jsx';
import { SignaturePad } from '../../components/ui/SignaturePad.jsx';
import { formatINR } from '../../utils/formatters.js';

const CONTAINER_TYPES = new Set(['section', 'conditional_section', 'container', 'card', 'columns', 'row']);

function validateSingleField(field, val) {
  const ftype = field.type || 'text';
  const v = field.validation || {};
  const customMsg = v.customMessage;

  if (field.required) {
    let empty;
    if (ftype === 'file_upload' || ftype === 'signature_field') {
      empty = !(isFileReferenceValue(val) || (typeof val === 'string' && val.trim().length > 0));
    } else if (typeof val === 'boolean') {
      empty = val === false;
    } else if (Array.isArray(val)) {
      empty = val.length === 0;
    } else {
      empty = val === undefined || val === null || String(val).trim() === '';
    }
    if (empty) {
      return customMsg || `${field.label || field.fieldId} is required.`;
    }
  }

  if (val === undefined || val === null || val === '' || typeof val === 'boolean' || Array.isArray(val)) {
    return null;
  }

  if (typeof val === 'object') {
    if (ftype === 'file_upload' && isFileReferenceValue(val) && field.maxSizeMb && val.sizeBytes) {
      const limitBytes = Number(field.maxSizeMb) * 1024 * 1024;
      if (Number(val.sizeBytes) > limitBytes) {
        return customMsg || `${field.label} exceeds maximum file size of ${field.maxSizeMb} MB.`;
      }
    }
    return null;
  }

  const strVal = String(val).trim();
  if (!strVal) return null;

  if (v.minLength !== '' && v.minLength !== undefined && strVal.length < Number(v.minLength)) {
    return customMsg || `Minimum ${v.minLength} characters required.`;
  }
  if (v.maxLength !== '' && v.maxLength !== undefined && strVal.length > Number(v.maxLength)) {
    return customMsg || `Maximum ${v.maxLength} characters allowed.`;
  }
  if ((ftype === 'email' || v.emailValidation) && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(strVal)) {
    return customMsg || 'Enter a valid email address.';
  }
  if ((ftype === 'phone' || v.phoneValidation) && strVal.replace(/[^0-9]/g, '').length < 10) {
    return customMsg || 'Enter a valid 10-digit phone number.';
  }
  if (ftype === 'url' && !/^https?:\/\/\S+$/i.test(strVal)) {
    return customMsg || 'Enter a valid URL starting with http:// or https://.';
  }
  if (ftype === 'number') {
    const num = Number(val);
    if (!Number.isFinite(num)) {
      return customMsg || 'Enter a valid number.';
    }
    if (v.min !== '' && v.min !== undefined && num < Number(v.min)) {
      return customMsg || `Value must be at least ${v.min}.`;
    }
    if (v.max !== '' && v.max !== undefined && num > Number(v.max)) {
      return customMsg || `Value must be at most ${v.max}.`;
    }
  }
  if (ftype === 'date') {
    if (field.minDate && strVal < String(field.minDate)) {
      return customMsg || `Date cannot be before ${field.minDate}.`;
    }
    if (field.maxDate && strVal > String(field.maxDate)) {
      return customMsg || `Date cannot be after ${field.maxDate}.`;
    }
  }
  if (v.pattern) {
    try {
      const regex = new RegExp(v.pattern);
      if (!regex.test(strVal)) {
        return customMsg || `${field.label || field.fieldId} does not match the required format.`;
      }
    } catch {
      // Ignore malformed regex
    }
  }
  return null;
}

export function validateFormValues(formFields = [], values = {}) {
  const errors = {};

  const walk = (fields) => {
    for (const field of fields || []) {
      if (!field || field.visible === false) continue;
      if (!evaluateVisibilityRule(field.visibilityRule, values)) continue;

      if (CONTAINER_TYPES.has(field.type) || (Array.isArray(field.children) && field.children.length > 0)) {
        if (Array.isArray(field.children) && field.children.length > 0) {
          walk(field.children);
        }
        continue;
      }

      if (LAYOUT_ONLY_FIELD_TYPES.has(field.type) || field.type === 'calculated' || !field.fieldId) {
        continue;
      }

      if (field.type === 'repeating_section') {
        const rows = Array.isArray(values[field.fieldId]) ? values[field.fieldId] : [];
        const minItems = field.minItems !== undefined && field.minItems !== '' ? Number(field.minItems) : field.required ? 1 : 0;
        const maxItems = field.maxItems !== undefined && field.maxItems !== '' ? Number(field.maxItems) : 50;
        if (rows.length < minItems) {
          errors[field.fieldId] = `${field.label || field.fieldId} requires at least ${minItems} ${minItems === 1 ? 'entry' : 'entries'}.`;
          continue;
        }
        if (rows.length > maxItems) {
          errors[field.fieldId] = `${field.label || field.fieldId} allows at most ${maxItems} entries.`;
          continue;
        }
        const itemFields = Array.isArray(field.itemFields) ? field.itemFields : [];
        rows.forEach((row, idx) => {
          for (const sub of itemFields) {
            if (!sub || sub.visible === false || LAYOUT_ONLY_FIELD_TYPES.has(sub.type) || sub.type === 'calculated' || !sub.fieldId) {
              continue;
            }
            if (!evaluateVisibilityRule(sub.visibilityRule, row || {})) continue;
            const subErr = validateSingleField(sub, row?.[sub.fieldId]);
            if (subErr) {
              errors[`${field.fieldId}[${idx}].${sub.fieldId}`] = subErr;
            }
          }
        });
        continue;
      }

      const err = validateSingleField(field, values[field.fieldId]);
      if (err) {
        errors[field.fieldId] = err;
      }
    }
  };

  walk(formFields);
  return errors;
}

function getColClass(colSpan) {
  if (colSpan === 12) return 'col-span-12';
  if (colSpan === 8) return 'col-span-12 md:col-span-8';
  if (colSpan === 4) return 'col-span-12 md:col-span-4';
  if (colSpan === 3) return 'col-span-12 md:col-span-3';
  if (colSpan === 2) return 'col-span-6 md:col-span-2';
  if (colSpan === 1) return 'col-span-6 md:col-span-1';
  return 'col-span-12 md:col-span-6';
}

function FileUploadControl({ field, value, onChange, onUploadFile, disabled, error }) {
  const [uploading, setUploading] = useState(false);
  const [localError, setLocalError] = useState('');

  const handleFilePick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setLocalError('');

    const maxMb = Number(field.maxSizeMb || 5);
    if (file.size > maxMb * 1024 * 1024) {
      setLocalError(`File exceeds ${maxMb} MB limit.`);
      return;
    }

    if (field.accept) {
      const allowedExts = String(field.accept)
        .split(',')
        .map((s) => s.trim().toLowerCase())
        .filter(Boolean);
      const fileExt = '.' + (file.name.split('.').pop() || '').toLowerCase();
      if (allowedExts.length > 0 && !allowedExts.includes(fileExt)) {
        setLocalError(`Unsupported file extension. Allowed: ${allowedExts.join(', ')}`);
        return;
      }
    }

    setUploading(true);
    try {
      const uploader = onUploadFile || uploadFormFile;
      const uploaded = await uploader(file, 'form_upload');
      onChange(uploaded);
    } catch (err) {
      setLocalError(err?.message || 'File upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const hasRef = isFileReferenceValue(value);
  const isImg = hasRef && String(value.mimeType || '').startsWith('image/');

  return (
    <div className="space-y-2">
      {!hasRef ? (
        <label className="flex items-center justify-between gap-3 px-3 py-2 border border-dashed border-slate-300 rounded-lg bg-slate-50/70 hover:bg-slate-50 cursor-pointer transition-colors">
          <div className="flex items-center gap-2 text-xs text-[#475569] min-w-0">
            {uploading ? (
              <Loader2 className="w-3.5 h-3.5 text-[#2563EB] animate-spin shrink-0" />
            ) : (
              <Paperclip className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            )}
            <span className="truncate">
              {uploading ? 'Uploading attachment...' : field.placeholder || `Choose file (${field.accept || 'PNG, JPG, PDF, CSV, TXT'} · max ${field.maxSizeMb || 5} MB)`}
            </span>
          </div>
          <span className="text-[11px] font-medium text-[#2563EB] shrink-0 whitespace-nowrap">
            {uploading ? 'Please wait' : 'Browse'}
          </span>
          <input
            type="file"
            accept={field.accept || '.png,.jpg,.jpeg,.webp,.pdf,.csv,.txt'}
            disabled={disabled || uploading}
            onChange={handleFilePick}
            className="sr-only"
          />
        </label>
      ) : (
        <div className="flex items-center justify-between gap-3 px-3 py-2 border border-slate-200 rounded-lg bg-white">
          <div className="flex items-center gap-2.5 min-w-0">
            {isImg && (value.url || value.dataUrl) ? (
              <AuthStorageImage
                src={value.url || value.dataUrl}
                alt={value.fileName || 'Attachment'}
                className="w-9 h-9 rounded border border-slate-200 object-cover shrink-0"
              />
            ) : (
              <div className="w-9 h-9 rounded border border-slate-200 bg-slate-50 flex items-center justify-center shrink-0">
                <Paperclip className="w-4 h-4 text-slate-500" />
              </div>
            )}
            <div className="min-w-0">
              <div className="text-xs font-medium text-[#111827] truncate">{value.fileName || value.fileId}</div>
              <div className="text-[11px] text-[#64748B] font-mono tabular-nums">
                {formatFileSize(value.sizeBytes) || value.mimeType || 'Attached'}
              </div>
            </div>
          </div>
          {!disabled && (
            <button
              type="button"
              onClick={() => onChange('')}
              className="p-1 text-slate-400 hover:text-[#DC2626] rounded cursor-pointer shrink-0"
              title="Remove attachment"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      )}
      {(localError || error) && <div className="text-[11px] text-[#DC2626]">{localError || error}</div>}
    </div>
  );
}

function RepeatingSectionControl({
  field,
  rows,
  onChangeRows,
  errors,
  contextData,
  formValues,
  customerOptions,
  productOptions,
  readOnly,
}) {
  const itemFields = Array.isArray(field.itemFields) ? field.itemFields : [];
  const minItems = field.minItems !== undefined && field.minItems !== '' ? Number(field.minItems) : field.required ? 1 : 0;
  const maxItems = field.maxItems !== undefined && field.maxItems !== '' ? Number(field.maxItems) : 50;

  const handleAddRow = () => {
    if (readOnly || rows.length >= maxItems) return;
    onChangeRows([...rows, buildRepeatingRowDefaults(itemFields)]);
  };

  const handleRemoveRow = (idx) => {
    if (readOnly || rows.length <= minItems) return;
    onChangeRows(rows.filter((_, i) => i !== idx));
  };

  const handleRowCellChange = (rowIdx, subFieldId, val) => {
    if (readOnly) return;
    const next = rows.map((r, i) => (i === rowIdx ? { ...(r || {}), [subFieldId]: val } : r));
    onChangeRows(next);
  };

  return (
    <div className="border border-slate-200 rounded-xl bg-slate-50/40 p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-semibold text-[#111827]">
            {field.label}
            {field.required && <span className="text-[#DC2626] ml-0.5">*</span>}
          </div>
          <div className="text-[11px] text-[#64748B] mt-0.5 tabular-nums">
            {field.helpText ? `${field.helpText} · ` : ''}
            {rows.length} of {maxItems} {rows.length === 1 ? 'entry' : 'entries'}
            {minItems > 0 ? ` · min ${minItems}` : ''}
          </div>
        </div>
        {!readOnly && (
          <button
            type="button"
            disabled={rows.length >= maxItems}
            onClick={handleAddRow}
            className="h-8 px-3 bg-white border border-slate-200 hover:border-slate-300 text-xs font-medium text-[#111827] rounded-lg inline-flex items-center gap-1.5 disabled:opacity-40 cursor-pointer whitespace-nowrap shrink-0"
          >
            <Plus className="w-3.5 h-3.5 text-[#2563EB]" />
            {field.addButtonLabel || 'Add Entry'}
          </button>
        )}
      </div>

      {errors[field.fieldId] && (
        <div className="text-xs text-[#DC2626] bg-red-50 border border-red-200 rounded-lg px-3 py-1.5">
          {errors[field.fieldId]}
        </div>
      )}

      {rows.length === 0 ? (
        <div className="text-xs text-[#64748B] border border-dashed border-slate-200 rounded-lg bg-white py-5 text-center">
          No entries added yet. Click &ldquo;{field.addButtonLabel || 'Add Entry'}&rdquo; to begin.
        </div>
      ) : (
        <div className="space-y-2.5">
          {rows.map((row, rowIdx) => {
            const safeRow = row || {};
            const { calculatedValues: rowCalc } = evaluateAllCalculatedFields(itemFields, safeRow, {
              ...contextData,
              ...formValues,
            });
            return (
              <div key={rowIdx} className="bg-white border border-slate-200 rounded-lg p-3 space-y-2.5">
                <div className="flex items-center justify-between pb-1.5 border-b border-slate-100">
                  <span className="text-[11px] font-semibold text-[#64748B] tabular-nums">Entry {rowIdx + 1}</span>
                  {!readOnly && (
                    <button
                      type="button"
                      disabled={rows.length <= minItems}
                      onClick={() => handleRemoveRow(rowIdx)}
                      className="text-slate-400 hover:text-[#DC2626] disabled:opacity-30 p-0.5 cursor-pointer"
                      title="Remove entry"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-12 gap-2.5">
                  {itemFields.map((sub) => {
                    if (!sub?.fieldId || sub.visible === false || LAYOUT_ONLY_FIELD_TYPES.has(sub.type)) return null;
                    if (!evaluateVisibilityRule(sub.visibilityRule, safeRow)) return null;

                    const subErr = errors[`${field.fieldId}[${rowIdx}].${sub.fieldId}`];
                    const subVal = safeRow[sub.fieldId] ?? sub.defaultValue ?? '';
                    const subCol = getColClass(sub.colSpan || 4);
                    const subDisabled = readOnly || Boolean(sub.readOnly);

                    if (sub.type === 'calculated') {
                      return (
                        <div key={sub.id || sub.fieldId} className={subCol}>
                          <Field label={sub.label}>
                            <Input
                              value={rowCalc[sub.fieldId] ?? 0}
                              readOnly
                              className="h-8 text-xs font-mono tabular-nums bg-slate-50 font-semibold"
                            />
                          </Field>
                        </div>
                      );
                    }

                    if (sub.type === 'product_selector') {
                      return (
                        <div key={sub.id || sub.fieldId} className={subCol}>
                          <Field label={sub.label} required={sub.required} error={subErr}>
                            <SearchableSelect
                              compact
                              disabled={subDisabled}
                              value={subVal}
                              options={productOptions}
                              placeholder={sub.placeholder || 'Select product...'}
                              searchPlaceholder="Search product or SKU..."
                              onChange={(val) => handleRowCellChange(rowIdx, sub.fieldId, val)}
                            />
                          </Field>
                        </div>
                      );
                    }

                    if (sub.type === 'customer_selector') {
                      return (
                        <div key={sub.id || sub.fieldId} className={subCol}>
                          <Field label={sub.label} required={sub.required} error={subErr}>
                            <SearchableSelect
                              compact
                              disabled={subDisabled}
                              value={subVal}
                              options={customerOptions}
                              placeholder={sub.placeholder || 'Select customer...'}
                              searchPlaceholder="Search customer or GSTIN..."
                              onChange={(val) => handleRowCellChange(rowIdx, sub.fieldId, val)}
                            />
                          </Field>
                        </div>
                      );
                    }

                    if (sub.type === 'dropdown' || sub.type === 'dynamic_dropdown') {
                      const opts = resolveDependentOptions(sub, safeRow);
                      return (
                        <div key={sub.id || sub.fieldId} className={subCol}>
                          <Field label={sub.label} required={sub.required} error={subErr}>
                            <Select
                              disabled={subDisabled}
                              value={subVal}
                              onChange={(e) => handleRowCellChange(rowIdx, sub.fieldId, e.target.value)}
                              className="h-8 text-xs"
                            >
                              <option value="">Select...</option>
                              {opts.map((o) => (
                                <option key={o} value={o}>
                                  {o}
                                </option>
                              ))}
                            </Select>
                          </Field>
                        </div>
                      );
                    }

                    if (sub.type === 'checkbox' || sub.type === 'switch') {
                      return (
                        <div key={sub.id || sub.fieldId} className={`${subCol} flex items-end pb-1`}>
                          <label className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                            <input
                              type="checkbox"
                              disabled={subDisabled}
                              checked={Boolean(subVal)}
                              onChange={(e) => handleRowCellChange(rowIdx, sub.fieldId, e.target.checked)}
                            />
                            <span>{sub.checkboxLabel || sub.label}</span>
                          </label>
                        </div>
                      );
                    }

                    return (
                      <div key={sub.id || sub.fieldId} className={subCol}>
                        <Field label={sub.label} required={sub.required} error={subErr}>
                          <Input
                            type={sub.type === 'number' ? 'number' : sub.type === 'date' ? 'date' : 'text'}
                            disabled={subDisabled}
                            value={subVal}
                            placeholder={sub.placeholder}
                            onChange={(e) => handleRowCellChange(rowIdx, sub.fieldId, e.target.value)}
                            className={`h-8 text-xs ${sub.type === 'number' ? 'font-mono tabular-nums' : ''}`}
                          />
                        </Field>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function DynamicFormRenderer({
  formFields = [],
  values = {},
  onChange,
  errors = {},
  contextData = {},
  onUploadFile = uploadFormFile,
  onUploadSignature = uploadSignatureDataUrl,
  readOnly = false,
  _calculatedMap = null,
}) {
  const [activeTabs, setActiveTabs] = useState({});

  const topCalculated = useMemo(() => {
    if (_calculatedMap) return _calculatedMap;
    return evaluateAllCalculatedFields(formFields, values, contextData).calculatedValues;
  }, [_calculatedMap, formFields, values, contextData]);

  const customerOptions = useMemo(() => {
    const list = Array.isArray(contextData.customers) ? contextData.customers : [];
    return list.map((c) => ({
      value: c.id,
      label: c.businessName || c.customerName || c.id,
      sublabel: [c.customerName && c.businessName ? c.customerName : '', c.state, c.gstin].filter(Boolean).join(' · '),
    }));
  }, [contextData.customers]);

  const productOptions = useMemo(() => {
    const list = Array.isArray(contextData.products) ? contextData.products : [];
    return list.map((p) => ({
      value: p.id,
      label: p.productName || p.id,
      sublabel: [p.productCode, p.hsnSac ? `HSN ${p.hsnSac}` : ''].filter(Boolean).join(' · '),
      badge: p.price !== undefined ? formatINR(p.price) : '',
    }));
  }, [contextData.products]);

  const handleFieldChange = (fieldId, val) => {
    if (readOnly || !onChange) return;
    onChange({ ...values, [fieldId]: val });
  };

  return (
    <div className="grid grid-cols-12 gap-4">
      {formFields.map((field) => {
        if (!field || field.visible === false) return null;
        if (!evaluateVisibilityRule(field.visibilityRule, values)) return null;

        const colClass = getColClass(field.colSpan);

        if (field.type === 'divider') {
          return <hr key={field.id || field.fieldId} className="col-span-12 border-slate-200 my-1" />;
        }
        if (field.type === 'spacer') {
          return <div key={field.id || field.fieldId} className="col-span-12 h-4" />;
        }
        if (field.type === 'tabs') {
          const tabOpts = Array.isArray(field.options) && field.options.length ? field.options : ['General'];
          const currentTab = activeTabs[field.id || field.fieldId] || tabOpts[0];
          return (
            <div key={field.id || field.fieldId} className={`${colClass} border-b border-slate-200 flex items-center gap-4 pb-1.5`}>
              {tabOpts.map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setActiveTabs((prev) => ({ ...prev, [field.id || field.fieldId]: tab }))}
                  className={`text-xs font-semibold pb-1.5 border-b-2 transition-colors cursor-pointer whitespace-nowrap ${
                    currentTab === tab
                      ? 'text-[#2563EB] border-[#2563EB]'
                      : 'text-[#64748B] border-transparent hover:text-[#111827]'
                  }`}
                >
                  {tab}
                </button>
              ))}
            </div>
          );
        }

        if (CONTAINER_TYPES.has(field.type)) {
          const children = Array.isArray(field.children) ? field.children : [];
          return (
            <div
              key={field.id || field.fieldId}
              className={`${colClass} border border-slate-200 bg-slate-50/40 rounded-xl p-4 space-y-3`}
            >
              <div>
                <div className="text-xs font-semibold text-[#111827]">{field.label}</div>
                {(field.helpText || field.placeholder) && (
                  <div className="text-[11px] text-[#64748B] mt-0.5">{field.helpText || field.placeholder}</div>
                )}
              </div>
              {children.length > 0 ? (
                <DynamicFormRenderer
                  formFields={children}
                  values={values}
                  onChange={onChange}
                  errors={errors}
                  contextData={contextData}
                  onUploadFile={onUploadFile}
                  onUploadSignature={onUploadSignature}
                  readOnly={readOnly}
                  _calculatedMap={topCalculated}
                />
              ) : (
                <div className="text-[11px] text-slate-400 italic">No nested fields configured in this section.</div>
              )}
            </div>
          );
        }

        if (field.type === 'repeating_section') {
          const rows = Array.isArray(values[field.fieldId]) ? values[field.fieldId] : [];
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <RepeatingSectionControl
                field={field}
                rows={rows}
                onChangeRows={(nextRows) => handleFieldChange(field.fieldId, nextRows)}
                errors={errors}
                contextData={contextData}
                formValues={values}
                customerOptions={customerOptions}
                productOptions={productOptions}
                readOnly={readOnly || Boolean(field.readOnly)}
              />
            </div>
          );
        }

        const val = values[field.fieldId] ?? field.defaultValue ?? '';
        const err = errors[field.fieldId];
        const hint = field.helpText || field.hint;
        const fieldDisabled = readOnly || Boolean(field.readOnly);

        if (field.type === 'calculated') {
          const calcVal = topCalculated[field.fieldId] ?? 0;
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} hint={hint || `Formula: ${field.formula || '0'}`}>
                <Input
                  value={calcVal}
                  readOnly
                  className="bg-slate-50 font-mono tabular-nums font-semibold text-[#111827]"
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'textarea' || field.type === 'address') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <Textarea
                  rows={3}
                  disabled={fieldDisabled}
                  value={val}
                  placeholder={field.placeholder}
                  onChange={(e) => handleFieldChange(field.fieldId, e.target.value)}
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'customer_selector') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <SearchableSelect
                  disabled={fieldDisabled}
                  value={val}
                  options={customerOptions}
                  placeholder={field.placeholder || `Select ${field.label}...`}
                  searchPlaceholder="Search customer name or GSTIN..."
                  searchable={field.searchable !== false}
                  onChange={(nextId) => handleFieldChange(field.fieldId, nextId)}
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'product_selector') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <SearchableSelect
                  disabled={fieldDisabled}
                  value={val}
                  options={productOptions}
                  placeholder={field.placeholder || `Select ${field.label}...`}
                  searchPlaceholder="Search product name, SKU, or HSN..."
                  searchable={field.searchable !== false}
                  onChange={(nextId) => handleFieldChange(field.fieldId, nextId)}
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'dropdown' || field.type === 'dynamic_dropdown') {
          const opts = resolveDependentOptions(field, values);
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                {field.searchable ? (
                  <SearchableSelect
                    disabled={fieldDisabled}
                    value={val}
                    options={opts}
                    placeholder={field.placeholder || `Select ${field.label}...`}
                    onChange={(nextVal) => handleFieldChange(field.fieldId, nextVal)}
                  />
                ) : (
                  <Select
                    disabled={fieldDisabled}
                    value={val}
                    onChange={(e) => handleFieldChange(field.fieldId, e.target.value)}
                  >
                    <option value="">{field.placeholder || `Select ${field.label}...`}</option>
                    {opts.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            </div>
          );
        }

        if (field.type === 'multiselect' || field.type === 'checkbox_group') {
          const selectedArr = Array.isArray(val) ? val : [];
          const opts = field.options || [];
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <div className="flex flex-wrap gap-3 pt-1">
                  {opts.map((o) => {
                    const checked = selectedArr.includes(o);
                    return (
                      <label key={o} className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                        <input
                          type="checkbox"
                          disabled={fieldDisabled}
                          checked={checked}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...selectedArr, o]
                              : selectedArr.filter((x) => x !== o);
                            handleFieldChange(field.fieldId, next);
                          }}
                        />
                        {o}
                      </label>
                    );
                  })}
                </div>
              </Field>
            </div>
          );
        }

        if (field.type === 'radio' || field.type === 'radio_group') {
          const opts = field.options || [];
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <div className="flex flex-wrap gap-4 pt-1">
                  {opts.map((o) => (
                    <label key={o} className="inline-flex items-center gap-1.5 text-xs text-[#111827] cursor-pointer">
                      <input
                        type="radio"
                        disabled={fieldDisabled}
                        name={field.fieldId}
                        value={o}
                        checked={val === o}
                        onChange={() => handleFieldChange(field.fieldId, o)}
                      />
                      {o}
                    </label>
                  ))}
                </div>
              </Field>
            </div>
          );
        }

        if (field.type === 'checkbox' || field.type === 'switch') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <label className="inline-flex items-center gap-2 text-sm text-[#111827] pt-1 cursor-pointer">
                  <input
                    type="checkbox"
                    disabled={fieldDisabled}
                    checked={Boolean(val)}
                    onChange={(e) => handleFieldChange(field.fieldId, e.target.checked)}
                  />
                  <span>{field.checkboxLabel || field.label}</span>
                </label>
              </Field>
            </div>
          );
        }

        if (field.type === 'file_upload') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} hint={hint}>
                <FileUploadControl
                  field={field}
                  value={val}
                  error={err}
                  disabled={fieldDisabled}
                  onUploadFile={onUploadFile}
                  onChange={(nextRef) => handleFieldChange(field.fieldId, nextRef)}
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'signature_field') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field label={field.label} required={field.required} error={err} hint={hint}>
                <SignaturePad
                  value={val}
                  mode={field.signatureMode || 'draw'}
                  placeholder={field.placeholder || 'Authorized Signatory Name'}
                  onUploadSignature={fieldDisabled ? undefined : onUploadSignature}
                  onChange={(nextVal) => handleFieldChange(field.fieldId, nextVal)}
                />
              </Field>
            </div>
          );
        }

        if (field.type === 'qr_field' || field.type === 'barcode_field') {
          return (
            <div key={field.id || field.fieldId} className={colClass}>
              <Field
                label={field.label}
                required={field.required}
                error={err}
                hint={hint || (field.type === 'qr_field' ? 'QR payload text / URL' : 'Barcode reference string')}
              >
                <Input
                  type="text"
                  disabled={fieldDisabled}
                  className="font-mono text-xs"
                  value={val}
                  placeholder={field.placeholder || (field.type === 'qr_field' ? 'https://...' : 'CODE-128')}
                  onChange={(e) => handleFieldChange(field.fieldId, e.target.value)}
                />
              </Field>
            </div>
          );
        }

        const inputType =
          field.type === 'number'
            ? 'number'
            : field.type === 'email'
              ? 'email'
              : field.type === 'phone'
                ? 'tel'
                : field.type === 'password'
                  ? 'password'
                  : field.type === 'date'
                    ? 'date'
                    : field.type === 'time'
                      ? 'time'
                      : field.type === 'datetime'
                        ? 'datetime-local'
                        : field.type === 'url'
                          ? 'url'
                          : 'text';

        return (
          <div key={field.id || field.fieldId} className={colClass}>
            <Field label={field.label} required={field.required} error={err} hint={hint}>
              <Input
                type={inputType}
                disabled={fieldDisabled}
                value={val}
                min={field.minDate || field.validation?.min}
                max={field.maxDate || field.validation?.max}
                placeholder={field.placeholder}
                className={field.type === 'number' ? 'font-mono tabular-nums' : ''}
                onChange={(e) => handleFieldChange(field.fieldId, e.target.value)}
              />
            </Field>
          </div>
        );
      })}
    </div>
  );
}
