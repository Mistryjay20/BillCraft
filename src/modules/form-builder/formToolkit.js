/**
 * Complete Form Builder Toolkit Categories:
 * Basic Input Components, Layout Components, and Advanced Components.
 */

export const FORM_TOOLKIT_CATEGORIES = [
  {
    id: 'basic',
    title: 'Basic Input Components',
    items: [
      { type: 'text', label: 'Text Input', defaultPlaceholder: 'Enter text...' },
      { type: 'textarea', label: 'Text Area', defaultPlaceholder: 'Enter detailed notes...' },
      { type: 'number', label: 'Number Input', defaultPlaceholder: '0' },
      { type: 'email', label: 'Email Input', defaultPlaceholder: 'name@company.in' },
      { type: 'phone', label: 'Phone Input', defaultPlaceholder: '+91 98250 00000' },
      { type: 'url', label: 'URL Input', defaultPlaceholder: 'https://...' },
      { type: 'password', label: 'Password Input', defaultPlaceholder: '••••••••' },
      { type: 'dropdown', label: 'Dropdown', options: ['Option 1', 'Option 2', 'Option 3'] },
      { type: 'multiselect', label: 'Multi-select Dropdown', options: ['Tag A', 'Tag B', 'Tag C'], allowMultiple: true },
      { type: 'checkbox', label: 'Checkbox', checkboxLabel: 'Confirm acknowledgement' },
      { type: 'checkbox_group', label: 'Checkbox Group', options: ['Include Packing', 'Insured Transit', 'Express Courier'] },
      { type: 'radio', label: 'Radio Button', options: ['Standard', 'Priority'] },
      { type: 'radio_group', label: 'Radio Group', options: ['Prepaid', 'Cash on Delivery', 'Net 15 Days'] },
      { type: 'date', label: 'Date Picker', dateFormat: 'yyyy-MM-dd' },
      { type: 'time', label: 'Time Picker' },
      { type: 'datetime', label: 'Date & Time Picker' },
      { type: 'file_upload', label: 'File Upload', accept: '.png,.jpg,.jpeg,.pdf,.csv,.txt', maxSizeMb: 5 },
      { type: 'switch', label: 'Switch / Toggle', checkboxLabel: 'Enable option' },
    ],
  },
  {
    id: 'layout',
    title: 'Layout Components',
    items: [
      { type: 'container', label: 'Container', colSpan: 12 },
      { type: 'section', label: 'Section', colSpan: 12 },
      { type: 'columns', label: 'Columns (2-Col)', colSpan: 12 },
      { type: 'row', label: 'Row', colSpan: 12 },
      {
        type: 'repeating_section',
        label: 'Repeating Section',
        colSpan: 12,
        addButtonLabel: 'Add Entry',
        minItems: 1,
        maxItems: 20,
        itemFields: [
          { id: 'rs_prod', fieldId: 'product_id', type: 'product_selector', label: 'Product / Service', colSpan: 4, required: false },
          { id: 'rs_desc', fieldId: 'item_name', type: 'text', label: 'Description', placeholder: 'Service or item details', colSpan: 3, required: true },
          { id: 'rs_qty', fieldId: 'quantity', type: 'number', label: 'Qty', defaultValue: 1, colSpan: 1, required: true },
          { id: 'rs_rate', fieldId: 'unit_price', type: 'number', label: 'Rate', defaultValue: 0, colSpan: 2, required: true },
          { id: 'rs_amt', fieldId: 'line_amount', type: 'calculated', label: 'Amount', formula: 'quantity * unit_price', colSpan: 2 },
        ],
      },
      { type: 'divider', label: 'Divider', colSpan: 12 },
      { type: 'spacer', label: 'Spacer', colSpan: 12 },
      { type: 'card', label: 'Card', colSpan: 12 },
      { type: 'tabs', label: 'Tabs', options: ['General', 'Shipping', 'Notes'], colSpan: 12 },
    ],
  },
  {
    id: 'advanced',
    title: 'Advanced Components',
    items: [
      { type: 'calculated', label: 'Calculated Field', formula: 'subtotal - discount' },
      { type: 'conditional_section', label: 'Conditional Section', colSpan: 12, children: [] },
      { type: 'dynamic_dropdown', label: 'Dynamic Dropdown', options: ['Gujarat (24)', 'Maharashtra (27)', 'Karnataka (29)'], searchable: true },
      { type: 'customer_selector', label: 'Customer Selector', searchable: true },
      { type: 'product_selector', label: 'Product Selector', searchable: true },
      { type: 'address', label: 'Address Field', colSpan: 12 },
      { type: 'signature_field', label: 'Signature Field', colSpan: 6, signatureMode: 'draw' },
      { type: 'qr_field', label: 'QR Code', colSpan: 6, errorCorrection: 'M' },
      { type: 'barcode_field', label: 'Barcode', colSpan: 6, barcodeFormat: 'CODE128' },
    ],
  },
];

const CONTAINER_TYPES = new Set(['section', 'conditional_section', 'container', 'card', 'columns', 'row']);

export function createFormFieldFromToolkitItem(item, categoryId) {
  const uid = `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
  const baseSlug = item.type.replace(/[^a-z0-9]/g, '_');
  const fieldId = `${baseSlug}_${uid.slice(-4)}`;

  return {
    id: `ff_${uid}`,
    fieldId,
    type: item.type,
    category: categoryId,
    label: item.label,
    name: fieldId,
    placeholder: item.defaultPlaceholder || '',
    helpText: '',
    defaultValue:
      item.type === 'checkbox' || item.type === 'switch'
        ? false
        : item.type === 'multiselect' || item.type === 'checkbox_group'
          ? []
          : '',
    colSpan: item.colSpan || 6,
    required: false,
    readOnly: false,
    visible: true,
    options: item.options ? [...item.options] : undefined,
    dependentOptions: ['dropdown', 'dynamic_dropdown'].includes(item.type)
      ? { parentFieldId: '', map: {} }
      : undefined,
    allowMultiple: item.allowMultiple || false,
    searchable: item.searchable !== undefined ? item.searchable : ['customer_selector', 'product_selector', 'dynamic_dropdown'].includes(item.type),
    checkboxLabel: item.checkboxLabel || item.label,
    checkedValue: 'Yes',
    dateFormat: item.dateFormat || 'yyyy-MM-dd',
    minDate: '',
    maxDate: '',
    formula: item.formula || '',
    accept: item.accept || '',
    maxSizeMb: item.maxSizeMb || 5,
    signatureMode: item.signatureMode || 'draw',
    errorCorrection: item.errorCorrection || 'M',
    barcodeFormat: item.barcodeFormat || 'CODE128',
    addButtonLabel: item.addButtonLabel || 'Add Entry',
    minItems: item.minItems ?? 1,
    maxItems: item.maxItems ?? 20,
    itemFields: item.itemFields
      ? item.itemFields.map((sub, i) => ({
          ...structuredClone(sub),
          id: `${sub.id}_${uid}_${i}`,
        }))
      : undefined,
    children: CONTAINER_TYPES.has(item.type) ? [] : undefined,
    visibilityRule: { action: 'show', logicMode: 'and', conditions: [] },
    validation: {
      min: '',
      max: '',
      minLength: '',
      maxLength: '',
      pattern: '',
      emailValidation: item.type === 'email',
      phoneValidation: item.type === 'phone',
      customMessage: '',
    },
    style: {
      align: 'left',
      padding: 12,
      margin: 0,
      textColor: '#111827',
      backgroundColor: '#FFFFFF',
      borderRadius: 8,
    },
  };
}
