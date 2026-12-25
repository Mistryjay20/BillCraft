import { useEffect, useState, useRef } from 'react';
import QRCode from 'qrcode';
import JsBarcode from 'jsbarcode';
import { getPaperDimensions, mmToPx } from '../../shared/paperSizes.js';
import {
  LAYOUT_ONLY_FIELD_TYPES,
  flattenFormFields,
  resolveBoundCustomValues,
  resolveTextBindings,
} from '../../shared/templateSchema.js';

function renderQuotationBody(value) {
  return String(value || '').split(/\r?\n/).map((raw, index) => {
    const line = raw.trim();
    if (!line) return <div key={index} className="h-1" />;
    if (line.startsWith('# ')) return <div key={index} className="font-bold text-[1.2em]">{line.slice(2)}</div>;
    if (line.startsWith('## ')) return <div key={index} className="font-semibold text-[1.08em]">{line.slice(3)}</div>;
    if (line.startsWith('- ')) return <div key={index} className="flex gap-1"><span aria-hidden="true">•</span><span>{line.slice(2)}</span></div>;
    return <p key={index} className="m-0">{line}</p>;
  });
}
import { fetchAuthorizedFileBlob } from '../services/api.js';
import { formatINR } from '../utils/formatters.js';

function AuthImage({ src, alt, style, className, fallback }) {
  const [resolvedSrc, setResolvedSrc] = useState('');
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let objectUrl = '';
    setFailed(false);
    if (!src) {
      setResolvedSrc('');
      return () => {};
    }
    if (String(src).startsWith('/api/v1/files/')) {
      fetchAuthorizedFileBlob(src)
        .then((blob) => {
          if (!active) return;
          objectUrl = URL.createObjectURL(blob);
          setResolvedSrc(objectUrl);
        })
        .catch(() => {
          if (active) setFailed(true);
        });
    } else {
      setResolvedSrc(src);
    }
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);

  if (!src || failed || !resolvedSrc) {
    return fallback || null;
  }
  return <img src={resolvedSrc} alt={alt} style={style} className={className} referrerPolicy="no-referrer" />;
}

function QrImage({ text, sizePx }) {
  const [src, setSrc] = useState('');
  useEffect(() => {
    let active = true;
    QRCode.toDataURL(text || 'BILLCRAFT', { margin: 1, width: 160 })
      .then((url) => {
        if (active) setSrc(url);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [text]);
  if (!src) return <div style={{ width: sizePx, height: sizePx }} className="bg-slate-100 border border-slate-200" />;
  return <img src={src} alt="QR Code" style={{ width: sizePx, height: sizePx }} className="object-contain" />;
}

function BarcodeSvg({ value, widthPx, heightPx }) {
  const svgRef = useRef(null);
  useEffect(() => {
    if (!svgRef.current) return;
    try {
      JsBarcode(svgRef.current, value || 'INV-2026-0001', {
        format: 'CODE128',
        displayValue: true,
        fontSize: 10,
        margin: 2,
        height: Math.max(18, heightPx - 14),
        width: 1.4,
      });
    } catch {
      // ignore invalid barcode chars
    }
  }, [value, heightPx]);
  return <svg ref={svgRef} style={{ maxWidth: widthPx, maxHeight: heightPx }} />;
}

export function DocumentPreviewRenderer({ template, snapshot, documentNumber = 'INV-2026-0001', zoom = 0.85 }) {
  const paper = getPaperDimensions(template?.paperConfig);
  const elements = Array.isArray(template?.documentElements) ? template.documentElements : [];
  const pages = Array.from(new Set(elements.map((e) => Number(e.page || 1)))).sort((a, b) => a - b);
  if (pages.length === 0) pages.push(1);

  const biz = snapshot?.business || {};
  const cust = snapshot?.customer || {};
  const meta = snapshot?.meta || {};
  const totals = snapshot?.totals || {};
  const customFields = snapshot?.customFields || {};
  const hasRealSnapshot = Boolean(snapshot?.customer || snapshot?.meta || snapshot?.totals);

  const boundCustom = resolveBoundCustomValues({
    formFields: template?.formFields || [],
    bindings: template?.bindings || [],
    values: customFields,
    contextData: {
      subtotal: totals.subtotal ?? 0,
      discount: totals.totalDiscount ?? 0,
    },
  });

  const payModeVal = boundCustom.payment_mode ?? meta.paymentMode ?? (hasRealSnapshot ? '' : 'NEFT / UPI');
  const upiIdVal = biz.upiId || (hasRealSnapshot ? '' : 'shreeenterprises@hdfcbank');
  const bankDetailsVal = biz.bankDetails || (hasRealSnapshot ? '' : 'HDFC Bank · A/C 50200012345678 · IFSC HDFC0000123');
  const payDetailsParts = [
    payModeVal ? `Mode: ${payModeVal}` : '',
    upiIdVal ? `UPI: ${upiIdVal}` : '',
    bankDetailsVal || '',
  ].filter(Boolean);

  const taxTotalVal = totals.taxTotal ?? (
    hasRealSnapshot
      ? Number(totals.cgstTotal || 0) + Number(totals.sgstTotal || 0) + Number(totals.igstTotal || 0)
      : Number(totals.cgstTotal ?? 900) + Number(totals.sgstTotal ?? 900) + Number(totals.igstTotal ?? 0)
  );
  const templateFont = template?.styling?.fontFamily || 'Plus Jakarta Sans';
  const unicodeFallback = `'Noto Sans', 'Noto Sans Devanagari', 'Noto Sans Gujarati', 'Noto Sans Tamil', 'Noto Sans Telugu', 'Noto Sans Kannada', 'Noto Sans Malayalam', 'Noto Sans Bengali', 'DejaVu Sans', sans-serif`;
  const resolveFontCss = (f) => {
    const clean = f || templateFont;
    if (String(clean).toLowerCase() === 'jetbrains mono') {
      return `'JetBrains Mono', 'DejaVu Sans Mono', ${unicodeFallback}`;
    }
    return `'${clean}', ${unicodeFallback}`;
  };
  const flatFormFields = flattenFormFields(template?.formFields || []).map((x) => x.field);

  const context = {
    ...customFields,
    ...boundCustom,
    business_name: biz.businessName || (hasRealSnapshot ? '' : 'Shree Enterprises'),
    business_legal_name: biz.legalName || biz.businessName || (hasRealSnapshot ? '' : 'Shree Enterprises Pvt Ltd'),
    business_trade_name: biz.tradeName || biz.businessName || (hasRealSnapshot ? '' : 'Shree Enterprises'),
    business_type: biz.businessType || (hasRealSnapshot ? '' : 'Proprietorship'),
    business_address: biz.address || (hasRealSnapshot ? '' : '402 Textile & Commercial Hub, Ring Road, Surat, Gujarat 395002'),
    business_city: biz.city || (hasRealSnapshot ? '' : 'Surat'),
    business_state: biz.state || (hasRealSnapshot ? '' : 'Gujarat'),
    business_state_code: biz.stateCode || (hasRealSnapshot ? '' : '24'),
    business_pincode: biz.pincode || (hasRealSnapshot ? '' : '395002'),
    business_phone: biz.phone || (hasRealSnapshot ? '' : '+91 98250 11223'),
    business_email: biz.email || (hasRealSnapshot ? '' : 'billing@shreeenterprises.in'),
    business_website: biz.website || (hasRealSnapshot ? '' : 'https://shreeenterprises.in'),
    business_gstin: biz.gstin || (hasRealSnapshot ? '' : '24AABCS1429B1Z5 (Demo)'),
    business_pan: biz.pan || (hasRealSnapshot ? '' : 'AABCS1429B'),
    business_bank_details: bankDetailsVal,
    business_upi: upiIdVal,
    business_logo: biz.logoUrl || (hasRealSnapshot ? '' : '/src/assets/images/shree_enterprises_logo_1794545384963.jpg'),
    authorized_signatory_name: biz.authorizedSignatoryName || (hasRealSnapshot ? '' : 'Rajesh Patel'),
    authorized_signatory_designation: biz.authorizedSignatoryDesignation || (hasRealSnapshot ? '' : 'Authorized Signatory'),
    authorized_signatory_signature: biz.signatureUrl || '',
    customer_name: cust.customerName || (hasRealSnapshot ? '' : 'Patel Traders'),
    customer_address: cust.billingAddress || (hasRealSnapshot ? '' : '14 APMC Market Yard, Navsari, Gujarat 396445'),
    customer_phone: cust.phone || (hasRealSnapshot ? '' : '+91 98791 44556'),
    customer_email: cust.email || (hasRealSnapshot ? '' : 'accounts@pateltraders.in'),
    customer_gstin: cust.gstin || (hasRealSnapshot ? '' : '24AAACP1092D1Z9 (Demo)'),
    customer_pan: cust.pan || (hasRealSnapshot ? '' : 'AAACP1092D'),
    customer_state: cust.state || (hasRealSnapshot ? '' : 'Gujarat'),
    customer_state_code: cust.stateCode || (hasRealSnapshot ? '' : '24'),
    invoice_number: documentNumber,
    invoice_date: meta.issueDate || (hasRealSnapshot ? '' : '2026-11-12'),
    due_date: meta.dueDate || meta.validUntil || (hasRealSnapshot ? '' : '2026-11-27'),
    reference_number: boundCustom.reference_number ?? meta.referenceNumber ?? (hasRealSnapshot ? '' : 'PO-2026-104'),
    payment_mode: payModeVal,
    payment_details: payDetailsParts.join(' | '),
    place_of_supply: meta.placeOfSupply || biz.state || (hasRealSnapshot ? '' : 'Gujarat'),
    subtotal: formatINR(totals.subtotal ?? (hasRealSnapshot ? 0 : 10000)),
    discount: formatINR(totals.totalDiscount ?? 0),
    cgst: formatINR(totals.cgstTotal ?? (hasRealSnapshot ? 0 : 900)),
    sgst: formatINR(totals.sgstTotal ?? (hasRealSnapshot ? 0 : 900)),
    igst: formatINR(totals.igstTotal ?? 0),
    tax_total: formatINR(taxTotalVal),
    round_off: formatINR(totals.roundOff ?? 0),
    grand_total: formatINR(totals.grandTotal ?? (hasRealSnapshot ? 0 : 11800)),
    amount_in_words: totals.amountInWords || (hasRealSnapshot ? '' : 'Rupees Eleven Thousand Eight Hundred Only'),
    terms_and_conditions: meta.termsAndConditions || biz.defaultTerms || (hasRealSnapshot ? '' : 'Subject to Surat jurisdiction.'),
    quotation_body_content: meta.bodyContent || (hasRealSnapshot ? '' : '# Project Scope\nWebsite development and deployment\n- Responsive design\n- 3 months of support'),
    qr_payload: upiIdVal
      ? `upi://pay?pa=${upiIdVal}&pn=${encodeURIComponent(biz.businessName || 'BillCraft Business')}&am=${Number(totals.grandTotal ?? (hasRealSnapshot ? 0 : 11800)).toFixed(2)}&cu=INR`
      : `BILLCRAFT|${documentNumber}|${biz.businessName || ''}|${Number(totals.grandTotal ?? 0).toFixed(2)}`,
    barcode_value: documentNumber,
  };

  const items = snapshot?.items || (
    hasRealSnapshot
      ? []
      : [
          { name: 'Office Chair', hsnSac: '9401', quantity: 2, unit: 'Nos', unitPrice: 4500, discountPercent: 0, gstRate: 18, totalTax: 1620, lineTotal: 10620 },
          { name: 'Keyboard', hsnSac: '8471', quantity: 1, unit: 'Nos', unitPrice: 1000, discountPercent: 0, gstRate: 18, totalTax: 180, lineTotal: 1180 },
        ]
  );

  const isThermal = paper.widthMm <= 90;
  const isGst = snapshot?.isGst !== false;

  return (
    <div className="space-y-6 flex flex-col items-center">
      {pages.map((pageNum, pageIdx) => {
        const pageContext = {
          ...context,
          page_number: String(pageIdx + 1),
          total_pages: String(pages.length),
        };
        const pageWidthPx = mmToPx(paper.widthMm, zoom);
        const pageHeightPx = mmToPx(paper.heightMm, zoom);
        const pageElements = elements.filter((e) => Number(e.page || 1) === pageNum && e.visible !== false);

        return (
          <div
            key={pageNum}
            style={{ width: pageWidthPx, minHeight: pageHeightPx, fontFamily: resolveFontCss(templateFont) }}
            className="bg-white border border-slate-300 shadow-sm relative shrink-0 print:shadow-none print:border-0"
          >
            {pageElements.map((rawEl) => {
              const el = {
                ...rawEl,
                type: rawEl.type === 'items_table' ? 'product_table' : rawEl.type,
                style: rawEl.style || rawEl.props?.style || {},
                content: rawEl.content !== undefined ? rawEl.content : rawEl.props?.content,
              };
              const style = el.style || {};
              const marginMm = Math.max(0, Number(style.margin || 0));
              const left = mmToPx(Number(el.x || 0) + marginMm, zoom);
              const top = mmToPx(Number(el.y || 0) + marginMm, zoom);
              const width = Math.max(4, mmToPx(Math.max(2, Number(el.width || 40) - marginMm * 2), zoom));
              const height = Math.max(2, mmToPx(Math.max(1, Number(el.height || 8) - marginMm * 2), zoom));

              if (el.type === 'divider' || el.type === 'line') {
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width,
                      height: 0,
                      borderTopWidth: Math.max(1, (style.strokeWidth || 1) * zoom),
                      borderTopStyle: style.strokeStyle === 'dashed' ? 'dashed' : 'solid',
                      borderTopColor: style.strokeColor || '#CBD5E1',
                    }}
                    className="absolute"
                  />
                );
              }

              if (el.type === 'rectangle' || el.type === 'border') {
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width,
                      height,
                      backgroundColor: style.backgroundColor || 'transparent',
                      border: `${Math.max(1, (style.borderWidth || 1) * zoom)}px solid ${style.borderColor || '#CBD5E1'}`,
                      borderRadius: mmToPx(style.borderRadius || 0, zoom),
                    }}
                    className="absolute"
                  />
                );
              }

              if (el.type === 'company_logo' || el.type === 'image') {
                const bkey = el.bindingKey;
                const boundUrl = bkey ? (pageContext[`${bkey}_url`] || (pageContext[`${bkey}_fileId`] ? `/api/v1/files/${pageContext[`${bkey}_fileId`]}` : '')) : '';
                const rawSrc = boundUrl || style.src || resolveTextBindings(el.content || `{{${bkey || 'business_logo'}}}`, pageContext);
                const imgSrc = rawSrc && !String(rawSrc).startsWith('{{') ? rawSrc : '';
                const placeholderBox = (
                  <div className="w-full h-full bg-slate-50 border border-slate-200 flex items-center justify-center text-[10px] font-bold text-slate-500">
                    {(context.business_name || 'BC').slice(0, 2).toUpperCase()}
                  </div>
                );
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width,
                      height,
                      padding: mmToPx(style.padding || 0, zoom),
                      borderRadius: mmToPx(style.borderRadius || 2, zoom),
                      border: style.borderWidth ? `${Math.max(1, style.borderWidth * zoom)}px solid ${style.borderColor || '#CBD5E1'}` : undefined,
                    }}
                    className="absolute overflow-hidden flex items-center justify-center"
                  >
                    {imgSrc ? (
                      <AuthImage
                        src={imgSrc}
                        alt={el.label || 'Image'}
                        style={{ objectFit: style.objectFit === 'cover' ? 'cover' : 'contain' }}
                        className="w-full h-full"
                        fallback={placeholderBox}
                      />
                    ) : placeholderBox}
                  </div>
                );
              }

              if (el.type === 'qr_code') {
                const qrText = resolveTextBindings(el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : '{{qr_payload}}'), pageContext);
                const side = Math.min(width, height);
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width: side,
                      height: side,
                      backgroundColor: style.backgroundColor || 'transparent',
                      padding: mmToPx(style.padding || 0, zoom),
                      borderRadius: mmToPx(style.borderRadius || 0, zoom),
                      border: style.borderWidth ? `${Math.max(1, style.borderWidth * zoom)}px solid ${style.borderColor || '#CBD5E1'}` : undefined,
                    }}
                    className="absolute flex items-center justify-center"
                  >
                    <QrImage text={qrText} sizePx={Math.max(12, side - mmToPx((style.padding || 0) * 2, zoom))} />
                  </div>
                );
              }

              if (el.type === 'barcode') {
                const code = resolveTextBindings(el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : '{{barcode_value}}'), pageContext);
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width,
                      height,
                      backgroundColor: style.backgroundColor || 'transparent',
                      padding: mmToPx(style.padding || 0, zoom),
                    }}
                    className="absolute flex items-center justify-center"
                  >
                    <BarcodeSvg value={code} widthPx={width} heightPx={height} />
                  </div>
                );
              }

              if (el.type === 'product_table') {
                const showHsn = style.showHsn !== false && isGst;
                const showTax = style.showTax !== false && isGst;
                const showUnit = style.showUnit !== false;
                const showDiscount = Boolean(style.showDiscount);
                return (
                  <div key={el.id} style={{ left, top, width, minHeight: height, fontFamily: resolveFontCss(style.fontFamily || templateFont) }} className="absolute overflow-visible">
                    <table
                      className="w-full border-collapse text-left"
                      style={{
                        fontSize: Math.max(8, (style.fontSize || (isThermal ? 7.5 : 9)) * zoom * 1.15),
                        borderColor: style.borderColor || '#CBD5E1',
                      }}
                    >
                      <thead>
                        <tr style={{ backgroundColor: style.headerBg || '#111827', color: style.headerColor || '#FFFFFF' }}>
                          {!isThermal && <th className="px-1.5 py-1 font-semibold">#</th>}
                          <th className="px-1.5 py-1 font-semibold">Item</th>
                          {!isThermal && showHsn && <th className="px-1.5 py-1 font-semibold">HSN</th>}
                          <th className="px-1.5 py-1 font-semibold text-right">Qty</th>
                          {!isThermal && showUnit && !isGst && <th className="px-1.5 py-1 font-semibold">Unit</th>}
                          <th className="px-1.5 py-1 font-semibold text-right">Rate</th>
                          {!isThermal && showDiscount && <th className="px-1.5 py-1 font-semibold text-right">Disc%</th>}
                          {!isThermal && showTax && (
                            <>
                              <th className="px-1.5 py-1 font-semibold text-right">GST%</th>
                              <th className="px-1.5 py-1 font-semibold text-right">Tax</th>
                            </>
                          )}
                          <th className="px-1.5 py-1 font-semibold text-right">Total</th>
                        </tr>
                      </thead>
                      <tbody>
                        {items.map((it, idx) => (
                          <tr key={idx} style={{ borderBottom: `1px solid ${style.borderColor || '#E2E8F0'}` }}>
                            {!isThermal && <td className="px-1.5 py-1 tabular-nums">{idx + 1}</td>}
                            <td className="px-1.5 py-1 font-medium text-[#111827]">{it.name}</td>
                            {!isThermal && showHsn && <td className="px-1.5 py-1 font-mono text-slate-600">{it.hsnSac || '-'}</td>}
                            <td className="px-1.5 py-1 text-right tabular-nums">
                              {it.quantity}{!isThermal && showUnit && isGst ? ` ${it.unit || 'Nos'}` : ''}
                            </td>
                            {!isThermal && showUnit && !isGst && <td className="px-1.5 py-1">{it.unit || 'Nos'}</td>}
                            <td className="px-1.5 py-1 text-right tabular-nums">{Number(it.unitPrice || 0).toFixed(2)}</td>
                            {!isThermal && showDiscount && <td className="px-1.5 py-1 text-right tabular-nums">{Number(it.discountPercent || 0)}%</td>}
                            {!isThermal && showTax && (
                              <>
                                <td className="px-1.5 py-1 text-right tabular-nums">{Number(it.gstRate || 0)}%</td>
                                <td className="px-1.5 py-1 text-right tabular-nums">{Number(it.totalTax || 0).toFixed(2)}</td>
                              </>
                            )}
                            <td className="px-1.5 py-1 text-right font-semibold tabular-nums">{Number(it.lineTotal || 0).toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                );
              }

              if (el.type === 'repeating_table') {
                const bkey = el.bindingKey;
                const repField =
                  flatFormFields.find((f) => f.type === 'repeating_section' && (f.fieldId === bkey || f.bindingKey === bkey)) ||
                  flatFormFields.find((f) => f.type === 'repeating_section');
                const sourceKey = bkey || repField?.fieldId || '';
                const rawRows = Array.isArray(pageContext[`${sourceKey}_rows`])
                  ? pageContext[`${sourceKey}_rows`]
                  : Array.isArray(customFields[`${sourceKey}_rows`])
                    ? customFields[`${sourceKey}_rows`]
                    : [];
                const itemCols = (repField?.itemFields || []).filter(
                  (sub) => sub?.fieldId && !LAYOUT_ONLY_FIELD_TYPES.has(sub.type)
                );
                const derivedCols =
                  itemCols.length > 0
                    ? itemCols
                    : rawRows[0] && typeof rawRows[0] === 'object'
                      ? Object.keys(rawRows[0])
                          .filter((k) => !k.endsWith('_label'))
                          .map((k) => ({ fieldId: k, label: k }))
                      : [{ fieldId: 'entry', label: 'Details' }];
                return (
                  <div key={el.id} style={{ left, top, width, minHeight: height }} className="absolute overflow-visible">
                    <table
                      className="w-full border-collapse text-left"
                      style={{ fontSize: Math.max(8, (style.fontSize || 8.5) * zoom * 1.15) }}
                    >
                      <thead>
                        <tr style={{ backgroundColor: style.headerBg || '#1E293B', color: '#FFFFFF' }}>
                          {derivedCols.map((c) => (
                            <th key={c.fieldId} className="px-1.5 py-1 font-semibold">
                              {c.label || c.fieldId}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {rawRows.length > 0 ? (
                          rawRows.map((row, rIdx) => (
                            <tr key={rIdx} className="border-b border-slate-200">
                              {derivedCols.map((c) => {
                                const val = row?.[`${c.fieldId}_label`] ?? row?.[c.fieldId] ?? '';
                                const display = typeof val === 'boolean' ? (val ? 'Yes' : 'No') : String(val);
                                return (
                                  <td key={c.fieldId} className="px-1.5 py-1 text-[#111827] tabular-nums">
                                    {display}
                                  </td>
                                );
                              })}
                            </tr>
                          ))
                        ) : (
                          <tr>
                            <td colSpan={derivedCols.length} className="px-1.5 py-1 text-slate-400">
                              No entries provided for {repField?.label || sourceKey || 'repeating section'}
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                );
              }

              if (el.type === 'signature') {
                const sigFileId = el.bindingKey ? pageContext[`${el.bindingKey}_fileId`] : '';
                const sigSrc =
                  (el.bindingKey && (pageContext[`${el.bindingKey}_url`] || (sigFileId ? `/api/v1/files/${sigFileId}` : ''))) ||
                  style.src ||
                  pageContext.authorized_signatory_signature;
                const resolvedSigText = resolveTextBindings(el.content || (el.bindingKey ? `{{${el.bindingKey}}}` : 'Authorized Signatory'), pageContext);
                return (
                  <div
                    key={el.id}
                    style={{
                      left,
                      top,
                      width,
                      minHeight: height,
                      fontFamily: resolveFontCss(style.fontFamily || templateFont),
                      fontSize: Math.max(8, Number(style.fontSize || 8.5) * zoom * 1.2),
                      fontWeight: style.fontWeight || '600',
                      color: style.color || '#111827',
                      textAlign: 'center',
                    }}
                    className="absolute flex flex-col justify-end"
                  >
                    {sigSrc && (
                      <AuthImage
                        src={sigSrc}
                        alt="Signature"
                        className="max-h-[55%] max-w-full object-contain mx-auto mb-1"
                      />
                    )}
                    <div className="border-t border-slate-400 pt-0.5 leading-tight whitespace-pre-wrap">
                      {resolvedSigText}
                    </div>
                  </div>
                );
              }

              const fallbackContent =
                el.type === 'page_number'
                  ? 'Page {{page_number}} of {{total_pages}}'
                  : (el.bindingKey ? `{{${el.bindingKey}}}` : '');
              const resolved = resolveTextBindings(el.content ?? fallbackContent, pageContext);
              return (
                <div
                  key={el.id}
                  style={{
                    left,
                    top,
                    width,
                    minHeight: height,
                    fontFamily: resolveFontCss(style.fontFamily || templateFont),
                    fontSize: Math.max(8, Number(style.fontSize || 9.5) * zoom * 1.2),
                    fontWeight: style.fontWeight || '400',
                    color: style.color || '#111827',
                    backgroundColor: style.backgroundColor || 'transparent',
                    border: style.borderWidth ? `${Math.max(1, Number(style.borderWidth) * zoom * 0.75)}px solid ${style.borderColor || '#CBD5E1'}` : undefined,
                    borderRadius: style.borderRadius ? mmToPx(style.borderRadius, zoom) : undefined,
                    padding: style.padding !== undefined ? mmToPx(style.padding, zoom) : undefined,
                    textAlign: style.align || 'left',
                    whiteSpace: 'pre-wrap',
                    overflowWrap: 'anywhere',
                    lineHeight: 1.35,
                  }}
                  className="absolute"
                >
                  {el.bindingKey === 'quotation_body_content' ? renderQuotationBody(pageContext.quotation_body_content) : resolved}
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
