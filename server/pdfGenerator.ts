import fs from 'node:fs';
import path from 'node:path';
import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';
import QRCode from 'qrcode';
import JsBarcode from 'jsbarcode';
import { getPaperDimensions } from '../shared/paperSizes.js';
import {
  LAYOUT_ONLY_FIELD_TYPES,
  flattenFormFields,
  resolveBoundCustomValues,
  resolveTextBindings,
} from '../shared/templateSchema.js';

function hexToRgb(hex: string | undefined, fallback: [number, number, number] = [17, 24, 39]): [number, number, number] {
  if (!hex || typeof hex !== 'string') return fallback;
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return fallback;
  const r = parseInt(clean.slice(0, 2), 16);
  const g = parseInt(clean.slice(2, 4), 16);
  const b = parseInt(clean.slice(4, 6), 16);
  if ([r, g, b].some(Number.isNaN)) return fallback;
  return [r, g, b];
}

function formatMoney(val: number | string): string {
  const n = Number(val || 0);
  return `Rs. ${new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(n)}`;
}

function loadLocalImageDataUri(urlOrPath: string | undefined): string | null {
  if (!urlOrPath) return null;
  try {
    if (urlOrPath.startsWith('data:image/')) return urlOrPath;
    if (urlOrPath.startsWith('/api/v1/files/') || urlOrPath.startsWith('http://') || urlOrPath.startsWith('https://')) {
      return null;
    }
    const rel = urlOrPath.replace(/^\/+/, '');
    const full = path.resolve(process.cwd(), rel);
    if (!fs.existsSync(full)) return null;
    const ext = path.extname(full).toLowerCase();
    const mime = ext === '.png' ? 'image/png' : 'image/jpeg';
    const b64 = fs.readFileSync(full).toString('base64');
    return `data:${mime};base64,${b64}`;
  } catch {
    return null;
  }
}

function resolveImageDataUri(
  src: string | undefined,
  attachmentDataUris: Record<string, string> = {}
): string | null {
  if (!src || typeof src !== 'string') return null;
  if (src.startsWith('data:image/')) {
    if (src.startsWith('data:image/png') || src.startsWith('data:image/jpeg') || src.startsWith('data:image/jpg')) {
      return src;
    }
    return null;
  }
  if (attachmentDataUris[src]) return attachmentDataUris[src];
  const fileMatch = src.match(/\/api\/v1\/files\/([a-zA-Z0-9_-]+)/);
  if (fileMatch && attachmentDataUris[fileMatch[1]]) {
    return attachmentDataUris[fileMatch[1]];
  }
  return loadLocalImageDataUri(src);
}

export interface PdfRenderPayload {
  documentNumber: string;
  documentKind: 'invoice' | 'quotation';
  template: {
    paperConfig?: any;
    formFields?: any[];
    documentElements?: any[];
    bindings?: any[];
    styling?: any;
  };
  snapshot: {
    business: Record<string, any>;
    customer: Record<string, any>;
    meta: Record<string, any>;
    customFields: Record<string, any>;
    items: any[];
    totals: Record<string, any>;
    isGst: boolean;
  };
  attachmentDataUris?: Record<string, string>;
}

export async function generateDocumentPdfBuffer(payload: PdfRenderPayload): Promise<Buffer> {
  const paper = getPaperDimensions(payload.template?.paperConfig);
  const orientation = paper.widthMm > paper.heightMm ? 'landscape' : 'portrait';
  const doc = new jsPDF({
    orientation,
    unit: 'mm',
    format: [paper.widthMm, paper.heightMm],
    compress: true,
  });

  const { snapshot, attachmentDataUris = {} } = payload;
  const biz = snapshot.business || {};
  const cust = snapshot.customer || {};
  const meta = snapshot.meta || {};
  const totals = snapshot.totals || {};

  const boundCustom = resolveBoundCustomValues({
    formFields: payload.template?.formFields || [],
    bindings: payload.template?.bindings || [],
    values: snapshot.customFields || {},
    contextData: {
      subtotal: totals.subtotal ?? 0,
      discount: totals.totalDiscount ?? 0,
    },
  });

  const context: Record<string, any> = {
    ...boundCustom,
    business_name: biz.businessName || biz.name || 'Shree Enterprises',
    business_address: biz.address || '',
    business_phone: biz.phone || '',
    business_email: biz.email || '',
    business_gstin: biz.gstin || '',
    business_logo: biz.logoUrl || '',
    customer_name: cust.customerName || cust.businessName || '',
    customer_address: cust.billingAddress || '',
    customer_phone: cust.phone || '',
    customer_gstin: cust.gstin || 'Unregistered',
    invoice_number: payload.documentNumber,
    invoice_date: meta.issueDate || '',
    due_date: meta.dueDate || meta.validUntil || '',
    reference_number: boundCustom.reference_number ?? meta.referenceNumber ?? '-',
    payment_mode: boundCustom.payment_mode ?? meta.paymentMode ?? '',
    place_of_supply: meta.placeOfSupply || biz.state || 'Gujarat',
    subtotal: formatMoney(totals.subtotal),
    discount: formatMoney(totals.totalDiscount),
    cgst: formatMoney(totals.cgstTotal),
    sgst: formatMoney(totals.sgstTotal),
    igst: formatMoney(totals.igstTotal),
    grand_total: formatMoney(totals.grandTotal),
    amount_in_words: totals.amountInWords || '',
    terms_and_conditions: meta.termsAndConditions || biz.defaultTerms || 'Subject to local jurisdiction.',
    qr_payload: `upi://pay?pa=${encodeURIComponent(biz.upiId || 'shreeenterprises@upi')}&pn=${encodeURIComponent(biz.businessName || 'Shree Enterprises')}&am=${Number(totals.grandTotal || 0).toFixed(2)}&cu=INR&tn=${encodeURIComponent(payload.documentNumber)}`,
    barcode_value: payload.documentNumber,
  };

  const flatFields = flattenFormFields(payload.template?.formFields || []).map((x: any) => x.field);
  const elements = Array.isArray(payload.template?.documentElements)
    ? payload.template.documentElements
    : [];

  const pages = Array.from(new Set(elements.map((e) => Number(e.page || 1)))).sort((a, b) => a - b);
  if (pages.length === 0) pages.push(1);

  for (let pIdx = 0; pIdx < pages.length; pIdx++) {
    const pageNum = pages[pIdx];
    if (pIdx > 0) {
      doc.addPage([paper.widthMm, paper.heightMm], orientation);
    }

    const pageElements = elements.filter((el) => Number(el.page || 1) === pageNum && el.visible !== false);

    for (const el of pageElements) {
      const x = Number(el.x || 0);
      const y = Number(el.y || 0);
      const w = Math.max(4, Number(el.width || 40));
      const h = Math.max(2, Number(el.height || 8));
      const style = el.style || {};

      if (el.type === 'divider' || el.type === 'line') {
        const [r, g, b] = hexToRgb(style.strokeColor, [203, 213, 225]);
        doc.setDrawColor(r, g, b);
        doc.setLineWidth(Math.max(0.2, Number(style.strokeWidth || 0.4) * 0.35));
        doc.line(x, y, x + w, y);
        continue;
      }

      if (el.type === 'rectangle' || el.type === 'border') {
        if (style.backgroundColor) {
          const [br, bg, bb] = hexToRgb(style.backgroundColor, [255, 255, 255]);
          doc.setFillColor(br, bg, bb);
        }
        const [sr, sg, sb] = hexToRgb(style.borderColor || style.strokeColor, [203, 213, 225]);
        doc.setDrawColor(sr, sg, sb);
        doc.setLineWidth(0.3);
        doc.roundedRect(
          x,
          y,
          w,
          h,
          Number(style.borderRadius || 0),
          Number(style.borderRadius || 0),
          style.backgroundColor ? 'FD' : 'S'
        );
        continue;
      }

      if (el.type === 'company_logo' || el.type === 'image') {
        const boundUrl = el.bindingKey ? (context[`${el.bindingKey}_url`] || context[`${el.bindingKey}_fileId`]) : null;
        const src = boundUrl
          ? String(boundUrl)
          : resolveTextBindings(el.content || `{{${el.bindingKey || 'business_logo'}}}`, context);
        const dataUri = resolveImageDataUri(src, attachmentDataUris);
        if (dataUri) {
          const format = dataUri.includes('image/png') ? 'PNG' : 'JPEG';
          doc.addImage(dataUri, format, x, y, w, h);
        } else {
          const labelText = resolveTextBindings(el.content || `{{${el.bindingKey || ''}}}`, context);
          doc.setDrawColor(203, 213, 225);
          doc.setFillColor(248, 250, 252);
          doc.roundedRect(x, y, w, h, 1, 1, 'FD');
          if (labelText && !labelText.startsWith('{{')) {
            doc.setTextColor(71, 85, 105);
            doc.setFont('helvetica', 'normal');
            doc.setFontSize(7.5);
            const lines = doc.splitTextToSize(labelText, Math.max(8, w - 4));
            doc.text(lines, x + 2, y + 4.5);
          }
        }
        continue;
      }

      if (el.type === 'qr_code') {
        const qrRaw = el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : '{{qr_payload}}');
        const qrText = resolveTextBindings(qrRaw, context);
        const safeQr = qrText && !qrText.startsWith('{{') ? qrText : context.qr_payload || payload.documentNumber;
        try {
          const qrDataUrl = await QRCode.toDataURL(safeQr, {
            margin: 1,
            width: 180,
            errorCorrectionLevel: el.errorCorrection || 'M',
          });
          const side = Math.min(w, h);
          doc.addImage(qrDataUrl, 'PNG', x, y, side, side);
        } catch {
          doc.rect(x, y, Math.min(w, h), Math.min(w, h));
        }
        continue;
      }

      if (el.type === 'barcode') {
        const rawCode = el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : '{{barcode_value}}');
        const resolvedCode = resolveTextBindings(rawCode, context).trim();
        const codeVal = resolvedCode && !resolvedCode.startsWith('{{') ? resolvedCode : payload.documentNumber;
        const format = el.barcodeFormat || 'CODE128';
        const holder: any = {};
        let bitstring = '';
        try {
          JsBarcode(holder, codeVal, { format, displayValue: false });
          bitstring = holder?.encodings?.[0]?.data || '';
        } catch {
          try {
            JsBarcode(holder, codeVal, { format: 'CODE128', displayValue: false });
            bitstring = holder?.encodings?.[0]?.data || '';
          } catch {
            bitstring = '';
          }
        }
        if (bitstring) {
          const moduleW = w / bitstring.length;
          const barH = Math.max(4, h - 4.2);
          doc.setFillColor(17, 24, 39);
          let runStart = -1;
          for (let i = 0; i <= bitstring.length; i++) {
            if (i < bitstring.length && bitstring[i] === '1') {
              if (runStart === -1) runStart = i;
            } else if (runStart !== -1) {
              doc.rect(x + runStart * moduleW, y, (i - runStart) * moduleW, barH, 'F');
              runStart = -1;
            }
          }
        } else {
          doc.setDrawColor(17, 24, 39);
          doc.rect(x, y, w, Math.max(4, h - 4.2));
        }
        doc.setTextColor(17, 24, 39);
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(7);
        doc.text(codeVal, x + w / 2, y + h - 0.5, { align: 'center' });
        continue;
      }

      if (el.type === 'repeating_table') {
        const repField =
          flatFields.find((f: any) => f.type === 'repeating_section' && (f.fieldId === el.bindingKey || f.bindingKey === el.bindingKey)) ||
          flatFields.find((f: any) => f.type === 'repeating_section');
        const sourceKey = el.bindingKey || repField?.fieldId || '';
        const rawRows = sourceKey && Array.isArray(context[`${sourceKey}_rows`])
          ? context[`${sourceKey}_rows`]
          : sourceKey && Array.isArray(snapshot.customFields?.[`${sourceKey}_rows`])
            ? snapshot.customFields[`${sourceKey}_rows`]
            : [];

        const itemCols = (repField?.itemFields || []).filter((sub: any) => sub?.fieldId && !LAYOUT_ONLY_FIELD_TYPES.has(sub.type));
        const derivedCols = itemCols.length > 0
          ? itemCols
          : rawRows.length > 0
            ? Object.keys(rawRows[0]).filter((k) => !k.endsWith('_label')).map((k) => ({ fieldId: k, label: k }))
            : [{ fieldId: 'entry', label: 'Details' }];

        const head = [derivedCols.map((c: any) => c.label || c.fieldId)];
        const body = rawRows.length > 0
          ? rawRows.map((r: any) =>
              derivedCols.map((c: any) => {
                const v = r[`${c.fieldId}_label`] ?? r[c.fieldId] ?? '';
                return typeof v === 'boolean' ? (v ? 'Yes' : 'No') : String(v);
              })
            )
          : [[`No entries provided for ${repField?.label || sourceKey || 'repeating section'}`]];

        const [hr, hg, hb] = hexToRgb(style.headerBg, [30, 41, 59]);
        autoTable(doc, {
          startY: y,
          margin: { left: x, right: Math.max(2, paper.widthMm - (x + w)) },
          tableWidth: w,
          head,
          body,
          theme: 'grid',
          showHead: 'everyPage',
          styles: {
            fontSize: 7.5,
            cellPadding: 1.8,
            textColor: [17, 24, 39],
            lineColor: [226, 232, 240],
            lineWidth: 0.2,
          },
          headStyles: {
            fillColor: [hr, hg, hb],
            textColor: [255, 255, 255],
            fontStyle: 'bold',
          },
        });
        continue;
      }

      if (el.type === 'product_table') {
        const isThermal = paper.widthMm <= 90;
        const head = isThermal
          ? [['Item', 'Qty', 'Rate', 'Total']]
          : snapshot.isGst
            ? [['#', 'Item / Description', 'HSN', 'Qty', 'Rate', 'GST%', 'Tax', 'Total']]
            : [['#', 'Item / Description', 'Qty', 'Unit', 'Rate', 'Disc%', 'Total']];

        const body = (snapshot.items || []).map((item, idx) => {
          if (isThermal) {
            return [
              String(item.name || ''),
              String(item.quantity || 0),
              Number(item.unitPrice || 0).toFixed(0),
              Number(item.lineTotal || 0).toFixed(2),
            ];
          }
          if (snapshot.isGst) {
            return [
              String(idx + 1),
              String(item.name || ''),
              String(item.hsnSac || '-'),
              `${item.quantity} ${item.unit || ''}`.trim(),
              Number(item.unitPrice || 0).toFixed(2),
              `${Number(item.gstRate || 0)}%`,
              Number(item.totalTax || 0).toFixed(2),
              Number(item.lineTotal || 0).toFixed(2),
            ];
          }
          return [
            String(idx + 1),
            String(item.name || ''),
            String(item.quantity || 0),
            String(item.unit || 'Nos'),
            Number(item.unitPrice || 0).toFixed(2),
            `${Number(item.discountPercent || 0)}%`,
            Number(item.lineTotal || 0).toFixed(2),
          ];
        });

        const [hr, hg, hb] = hexToRgb(style.headerBg, [17, 24, 39]);
        autoTable(doc, {
          startY: y,
          margin: { left: x, right: Math.max(2, paper.widthMm - (x + w)) },
          tableWidth: w,
          head,
          body,
          theme: 'grid',
          showHead: 'everyPage',
          styles: {
            fontSize: isThermal ? 6.5 : 8,
            cellPadding: isThermal ? 1 : 2,
            textColor: [17, 24, 39],
            lineColor: [226, 232, 240],
            lineWidth: 0.2,
          },
          headStyles: {
            fillColor: [hr, hg, hb],
            textColor: [255, 255, 255],
            fontStyle: 'bold',
          },
          columnStyles: isThermal
            ? { 1: { halign: 'right' }, 2: { halign: 'right' }, 3: { halign: 'right' } }
            : snapshot.isGst
              ? {
                  0: { halign: 'center', cellWidth: 8 },
                  3: { halign: 'right' },
                  4: { halign: 'right' },
                  5: { halign: 'right' },
                  6: { halign: 'right' },
                  7: { halign: 'right', fontStyle: 'bold' },
                }
              : {
                  0: { halign: 'center', cellWidth: 8 },
                  2: { halign: 'right' },
                  4: { halign: 'right' },
                  5: { halign: 'right' },
                  6: { halign: 'right', fontStyle: 'bold' },
                },
        });
        continue;
      }

      // Text / Business / Customer / Invoice / Financial / Signature / Terms blocks
      if (style.backgroundColor) {
        const [br, bg, bb] = hexToRgb(style.backgroundColor, [248, 250, 252]);
        doc.setFillColor(br, bg, bb);
        const [sr, sg, sb] = hexToRgb(style.borderColor, [203, 213, 225]);
        doc.setDrawColor(sr, sg, sb);
        doc.setLineWidth(0.25);
        doc.roundedRect(x, y, w, h, Number(style.borderRadius || 1.5), Number(style.borderRadius || 1.5), 'FD');
      }

      if (el.type === 'signature') {
        const sigRefUrl = el.bindingKey ? (context[`${el.bindingKey}_url`] || context[`${el.bindingKey}_fileId`]) : null;
        const resolvedRaw = resolveTextBindings(el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : ''), context);
        const sigDataUri = resolveImageDataUri(sigRefUrl ? String(sigRefUrl) : resolvedRaw, attachmentDataUris);

        if (sigDataUri) {
          const format = sigDataUri.includes('image/png') ? 'PNG' : 'JPEG';
          const imgH = Math.max(4, h - 7);
          const imgW = Math.min(w - 4, imgH * 2.8);
          const imgX = x + (w - imgW) / 2;
          doc.addImage(sigDataUri, format, imgX, y + 0.5, imgW, imgH);
        }

        doc.setDrawColor(148, 163, 184);
        doc.setLineWidth(0.3);
        doc.line(x + 4, y + h - 5.5, x + w - 4, y + h - 5.5);

        const captionText = sigDataUri
          ? (el.label || 'Authorized Signatory')
          : resolvedRaw || el.label || 'Authorized Signatory';
        const fontSizePt = Number(style.fontSize || 8.5);
        const [tr, tg, tb] = hexToRgb(style.color, [17, 24, 39]);
        doc.setTextColor(tr, tg, tb);
        doc.setFont('helvetica', Number(style.fontWeight || 600) >= 600 ? 'bold' : 'normal');
        doc.setFontSize(fontSizePt);
        const lines = doc.splitTextToSize(captionText, Math.max(8, w - 4));
        doc.text(lines, x + w / 2, y + h - 2.5, { align: 'center' });
        continue;
      }

      const rawText = el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : '');
      const resolved = resolveTextBindings(rawText, context);
      const fontSizePt = Number(style.fontSize || 9);
      const [tr, tg, tb] = hexToRgb(style.color, [17, 24, 39]);

      doc.setTextColor(tr, tg, tb);
      doc.setFont('helvetica', Number(style.fontWeight || 400) >= 600 ? 'bold' : 'normal');
      doc.setFontSize(fontSizePt);

      const align = (style.align === 'right' || style.align === 'center') ? style.align : 'left';
      const pad = Number(style.padding || (style.backgroundColor ? 2 : 0));
      const textX = align === 'right' ? x + w - pad : align === 'center' ? x + w / 2 : x + pad;
      const textY = y + fontSizePt * 0.35 + pad;

      const lines = doc.splitTextToSize(resolved, Math.max(8, w - pad * 2));
      doc.text(lines, textX, textY, { align });
    }
  }

  const arrayBuffer = doc.output('arraybuffer');
  return Buffer.from(arrayBuffer);
}
