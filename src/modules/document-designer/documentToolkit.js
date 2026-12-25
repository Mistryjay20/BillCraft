/**
 * Document Design Mode Toolkit Elements in canonical millimeter (mm) dimensions.
 */

export const DOCUMENT_TOOLKIT_CATEGORIES = [
  {
    id: 'text',
    title: 'Text Elements',
    items: [
      { type: 'heading', label: 'Heading', width: 80, height: 10, content: 'DOCUMENT HEADING', style: { fontSize: 16, fontWeight: '700', color: '#111827', align: 'left' } },
      { type: 'subheading', label: 'Subheading', width: 75, height: 8, content: 'Section Subheading', style: { fontSize: 12, fontWeight: '600', color: '#334155', align: 'left' } },
      { type: 'paragraph', label: 'Paragraph', width: 95, height: 16, content: 'Enter paragraph copy or bind {{delivery_notes}}.', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'label', label: 'Label', width: 45, height: 6, content: 'FIELD LABEL', style: { fontSize: 8, fontWeight: '700', color: '#64748B', align: 'left' } },
      { type: 'custom_text', label: 'Custom Text', width: 65, height: 8, content: 'Custom static text', style: { fontSize: 9.5, fontWeight: '400', color: '#111827', align: 'left' } },
      { type: 'dynamic_text', label: 'Dynamic Text', width: 65, height: 8, bindingKey: 'payment_mode', content: 'Mode: {{payment_mode}}', style: { fontSize: 9.5, fontWeight: '500', color: '#2563EB', align: 'left' } },
    ],
  },
  {
    id: 'business',
    title: 'Business Elements',
    items: [
      { type: 'company_logo', label: 'Company Logo', width: 22, height: 22, bindingKey: 'business_logo', content: '{{business_logo}}', style: { objectFit: 'contain' } },
      { type: 'business_name', label: 'Business Name', width: 80, height: 8, bindingKey: 'business_name', content: '{{business_name}}', style: { fontSize: 14, fontWeight: '700', color: '#111827', align: 'left' } },
      { type: 'business_address', label: 'Business Address', width: 85, height: 12, bindingKey: 'business_address', content: '{{business_address}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'business_phone', label: 'Business Phone', width: 60, height: 6, bindingKey: 'business_phone', content: 'Ph: {{business_phone}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'business_email', label: 'Business Email', width: 65, height: 6, bindingKey: 'business_email', content: '{{business_email}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'business_gstin', label: 'GSTIN', width: 70, height: 6, bindingKey: 'business_gstin', content: 'GSTIN: {{business_gstin}}', style: { fontSize: 9, fontWeight: '600', color: '#111827', align: 'left' } },
      { type: 'business_pan', label: 'PAN Number', width: 60, height: 6, bindingKey: 'business_pan', content: 'PAN: {{business_pan}}', style: { fontSize: 9, fontWeight: '600', color: '#111827', align: 'left' } },
      { type: 'business_bank_details', label: 'Bank Details', width: 95, height: 12, bindingKey: 'business_bank_details', content: 'Bank: {{business_bank_details}}', style: { fontSize: 8.5, fontWeight: '400', color: '#334155', align: 'left' } },
      { type: 'business_upi', label: 'UPI ID', width: 65, height: 6, bindingKey: 'business_upi', content: 'UPI: {{business_upi}}', style: { fontSize: 9, fontWeight: '500', color: '#334155', align: 'left' } },
      { type: 'authorized_signatory', label: 'Signatory Details', width: 60, height: 10, bindingKey: 'authorized_signatory_name', content: '{{authorized_signatory_name}}\n{{authorized_signatory_designation}}', style: { fontSize: 8.5, fontWeight: '600', color: '#111827', align: 'center' } },
    ],
  },
  {
    id: 'customer',
    title: 'Customer Elements',
    items: [
      { type: 'customer_name', label: 'Customer Name', width: 80, height: 7, bindingKey: 'customer_name', content: '{{customer_name}}', style: { fontSize: 11, fontWeight: '700', color: '#111827', align: 'left' } },
      { type: 'customer_address', label: 'Customer Address', width: 85, height: 12, bindingKey: 'customer_address', content: '{{customer_address}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'customer_phone', label: 'Customer Phone', width: 60, height: 6, bindingKey: 'customer_phone', content: 'Ph: {{customer_phone}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'customer_email', label: 'Customer Email', width: 65, height: 6, bindingKey: 'customer_email', content: '{{customer_email}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'left' } },
      { type: 'customer_gstin', label: 'Customer GSTIN', width: 70, height: 6, bindingKey: 'customer_gstin', content: 'GSTIN: {{customer_gstin}}', style: { fontSize: 9, fontWeight: '600', color: '#111827', align: 'left' } },
      { type: 'customer_pan', label: 'Customer PAN', width: 60, height: 6, bindingKey: 'customer_pan', content: 'PAN: {{customer_pan}}', style: { fontSize: 9, fontWeight: '500', color: '#475569', align: 'left' } },
    ],
  },
  {
    id: 'invoice',
    title: 'Invoice & Quotation Elements',
    items: [
      { type: 'invoice_number', label: 'Invoice / Quote Number', width: 65, height: 6, bindingKey: 'invoice_number', content: 'Invoice #: {{invoice_number}}', style: { fontSize: 10, fontWeight: '600', color: '#111827', align: 'right' } },
      { type: 'invoice_date', label: 'Issue Date', width: 55, height: 6, bindingKey: 'invoice_date', content: 'Date: {{invoice_date}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'right' } },
      { type: 'due_date', label: 'Due / Valid Until Date', width: 55, height: 6, bindingKey: 'due_date', content: 'Due: {{due_date}}', style: { fontSize: 9, fontWeight: '400', color: '#475569', align: 'right' } },
      { type: 'reference_number', label: 'Reference Number', width: 60, height: 6, bindingKey: 'reference_number', content: 'Ref: {{reference_number}}', style: { fontSize: 9, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'place_of_supply', label: 'Place of Supply', width: 65, height: 6, bindingKey: 'place_of_supply', content: 'Place of Supply: {{place_of_supply}}', style: { fontSize: 9, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'payment_details', label: 'Payment Details', width: 95, height: 10, bindingKey: 'payment_details', content: '{{payment_details}}', style: { fontSize: 8.5, fontWeight: '400', color: '#334155', align: 'left' } },
    ],
  },
  {
    id: 'financial',
    title: 'Financial Elements',
    items: [
      { type: 'product_table', label: 'Product Table', width: 170, height: 80, bindingKey: 'items_table', content: '{{items_table}}', style: { headerBg: '#111827', headerColor: '#FFFFFF', borderColor: '#CBD5E1', fontSize: 9, showHsn: true, showTax: true, showDiscount: false, showUnit: true } },
      { type: 'repeating_table', label: 'Repeating Section Table', width: 170, height: 48, bindingKey: '', content: '', style: { headerBg: '#1E293B', headerColor: '#FFFFFF', fontSize: 8.5 } },
      { type: 'quantity', label: 'Quantity', width: 35, height: 6, content: 'Qty', style: { fontSize: 9, fontWeight: '600', color: '#111827', align: 'right' } },
      { type: 'unit_price', label: 'Unit Price', width: 40, height: 6, content: 'Unit Price', style: { fontSize: 9, fontWeight: '600', color: '#111827', align: 'right' } },
      { type: 'subtotal', label: 'Subtotal', width: 60, height: 6, bindingKey: 'subtotal', content: 'Subtotal: {{subtotal}}', style: { fontSize: 9.5, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'discount', label: 'Discount', width: 60, height: 6, bindingKey: 'discount', content: 'Discount: {{discount}}', style: { fontSize: 9.5, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'cgst', label: 'CGST', width: 60, height: 6, bindingKey: 'cgst', content: 'CGST: {{cgst}}', style: { fontSize: 9.5, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'sgst', label: 'SGST', width: 60, height: 6, bindingKey: 'sgst', content: 'SGST: {{sgst}}', style: { fontSize: 9.5, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'igst', label: 'IGST', width: 60, height: 6, bindingKey: 'igst', content: 'IGST: {{igst}}', style: { fontSize: 9.5, fontWeight: '500', color: '#334155', align: 'right' } },
      { type: 'tax_total', label: 'Total Tax (GST)', width: 60, height: 6, bindingKey: 'tax_total', content: 'Total Tax: {{tax_total}}', style: { fontSize: 9.5, fontWeight: '600', color: '#1E293B', align: 'right' } },
      { type: 'grand_total', label: 'Grand Total', width: 68, height: 10, bindingKey: 'grand_total', content: 'Grand Total: {{grand_total}}', style: { fontSize: 12, fontWeight: '700', color: '#2563EB', backgroundColor: '#EFF6FF', borderColor: '#BFDBFE', borderWidth: 1, borderRadius: 3, padding: 2, align: 'right' } },
      { type: 'amount_in_words', label: 'Amount in Words', width: 100, height: 12, bindingKey: 'amount_in_words', content: 'Amount in Words:\n{{amount_in_words}}', style: { fontSize: 9, fontWeight: '600', color: '#1E293B', align: 'left' } },
    ],
  },
  {
    id: 'visual',
    title: 'Visual Elements',
    items: [
      { type: 'image', label: 'Image', width: 28, height: 22, content: '/src/assets/images/shree_enterprises_logo_1794545384963.jpg', style: { objectFit: 'contain' } },
      { type: 'signature', label: 'Signature', width: 50, height: 16, bindingKey: 'authorized_signatory_signature', content: 'Authorized Signatory\n{{business_name}}', style: { fontSize: 8.5, fontWeight: '600', color: '#111827', align: 'center' } },
      { type: 'qr_code', label: 'QR Code', width: 24, height: 24, bindingKey: 'qr_payload', content: '{{qr_payload}}', style: {} },
      { type: 'barcode', label: 'Barcode', width: 50, height: 14, bindingKey: 'barcode_value', content: '{{barcode_value}}', style: {} },
      { type: 'rectangle', label: 'Rectangle', width: 60, height: 25, content: '', style: { backgroundColor: '#F8FAFC', borderColor: '#CBD5E1', borderWidth: 1, borderRadius: 2 } },
      { type: 'line', label: 'Line', width: 80, height: 1, content: '', style: { strokeColor: '#CBD5E1', strokeWidth: 1, strokeStyle: 'solid' } },
      { type: 'border', label: 'Border Box', width: 180, height: 40, content: '', style: { backgroundColor: 'transparent', borderColor: '#94A3B8', borderWidth: 1, borderRadius: 2 } },
      { type: 'divider', label: 'Divider', width: 170, height: 1, content: '', style: { strokeColor: '#E2E8F0', strokeWidth: 1, strokeStyle: 'solid' } },
      { type: 'terms_and_conditions', label: 'Terms & Conditions', width: 110, height: 20, bindingKey: 'terms_and_conditions', content: 'Terms & Conditions:\n{{terms_and_conditions}}', style: { fontSize: 8, fontWeight: '400', color: '#64748B', align: 'left' } },
    ],
  },
];

export function createDocumentElementFromToolkit(item, xMm = 15, yMm = 20, page = 1) {
  return {
    id: `el_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    type: item.type,
    category: item.category || 'text',
    label: item.label,
    page,
    x: Math.round(xMm * 10) / 10,
    y: Math.round(yMm * 10) / 10,
    width: item.width || 50,
    height: item.height || 10,
    bindingKey: item.bindingKey || '',
    content: item.content ?? '',
    style: structuredClone(item.style || { fontSize: 10, fontWeight: '400', color: '#111827', align: 'left' }),
    visible: true,
    locked: false,
  };
}
