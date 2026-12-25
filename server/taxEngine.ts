/**
 * Independent Backend GST & Tax Calculation Engine.
 * All monetary math uses exact integer paise (1 INR = 100 paise)
 * to eliminate IEEE-754 floating-point drift.
 */

export interface TaxLineInput {
  productId?: string | null;
  name: string;
  code?: string;
  hsnSac?: string;
  unit?: string;
  quantity: number | string;
  unitPrice: number | string; // INR
  discountPercent?: number | string;
  gstRate?: number | string; // e.g., 0, 5, 12, 18, 28
  taxInclusive?: boolean;
}

export interface TaxCalculationInput {
  isGst: boolean;
  businessState: string;
  placeOfSupply: string;
  documentDiscountAmount?: number | string; // optional flat INR discount
  roundOffEnabled?: boolean;
  items: TaxLineInput[];
}

export interface ComputedLineItem {
  productId: string | null;
  name: string;
  code: string;
  hsnSac: string;
  unit: string;
  quantity: number;
  unitPrice: number;
  discountPercent: number;
  discountAmount: number;
  taxableValue: number;
  gstRate: number;
  cgstRate: number;
  sgstRate: number;
  igstRate: number;
  cgstAmount: number;
  sgstAmount: number;
  igstAmount: number;
  totalTax: number;
  lineTotal: number;
  taxInclusive: boolean;
}

export interface TaxBreakdownSummary {
  hsnSac: string;
  gstRate: number;
  taxableValue: number;
  cgstAmount: number;
  sgstAmount: number;
  igstAmount: number;
  totalTax: number;
}

export interface TaxCalculationResult {
  isGst: boolean;
  supplyType: 'intra_state' | 'inter_state' | 'non_gst';
  subtotal: number;
  itemDiscountTotal: number;
  documentDiscount: number;
  totalDiscount: number;
  taxableTotal: number;
  cgstTotal: number;
  sgstTotal: number;
  igstTotal: number;
  totalTax: number;
  roundOff: number;
  grandTotal: number;
  amountInWords: string;
  items: ComputedLineItem[];
  taxBreakdowns: TaxBreakdownSummary[];
}

function toPaise(amount: number | string | undefined | null): number {
  const n = Number(amount ?? 0);
  if (!Number.isFinite(n)) return 0;
  return Math.round(n * 100);
}

function fromPaise(paise: number): number {
  return Math.round(paise) / 100;
}

function normalizeState(state: string | undefined | null): string {
  return String(state || '')
    .trim()
    .toLowerCase()
    .replace(/\s*\(\d+\)\s*$/, '');
}

const ONES = [
  '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
  'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
  'Seventeen', 'Eighteen', 'Nineteen',
];
const TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];

function twoDigitWords(n: number): string {
  if (n < 20) return ONES[n];
  return `${TENS[Math.floor(n / 10)]}${n % 10 ? ' ' + ONES[n % 10] : ''}`.trim();
}

function integerToIndianWords(num: number): string {
  if (num === 0) return 'Zero';
  let n = Math.floor(Math.abs(num));
  const parts: string[] = [];

  const crore = Math.floor(n / 10000000);
  n %= 10000000;
  if (crore > 0) parts.push(`${integerToIndianWords(crore)} Crore`);

  const lakh = Math.floor(n / 100000);
  n %= 100000;
  if (lakh > 0) parts.push(`${twoDigitWords(lakh)} Lakh`);

  const thousand = Math.floor(n / 1000);
  n %= 1000;
  if (thousand > 0) parts.push(`${twoDigitWords(thousand)} Thousand`);

  const hundred = Math.floor(n / 100);
  n %= 100;
  if (hundred > 0) parts.push(`${ONES[hundred]} Hundred`);

  if (n > 0) {
    if (parts.length > 0) parts.push('and');
    parts.push(twoDigitWords(n));
  }

  return parts.join(' ');
}

export function amountToIndianWords(amount: number): string {
  const paiseTotal = Math.round(Math.abs(amount) * 100);
  const rupees = Math.floor(paiseTotal / 100);
  const paise = paiseTotal % 100;
  if (rupees === 0 && paise === 0) return 'Rupees Zero Only';
  const rupeePart = rupees > 0 ? `Rupees ${integerToIndianWords(rupees)}` : '';
  const paisePart = paise > 0 ? `${rupees > 0 ? ' and ' : ''}${twoDigitWords(paise)} Paise` : '';
  return `${rupeePart}${paisePart} Only`;
}

export function formatINR(value: number | string): string {
  const num = Number(value || 0);
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function calculateDocumentTaxes(input: TaxCalculationInput): TaxCalculationResult {
  const isGst = Boolean(input.isGst);
  const isInterState = isGst && normalizeState(input.businessState) !== normalizeState(input.placeOfSupply) && normalizeState(input.placeOfSupply) !== '';
  const supplyType: 'intra_state' | 'inter_state' | 'non_gst' = !isGst
    ? 'non_gst'
    : isInterState
      ? 'inter_state'
      : 'intra_state';

  let subtotalPaise = 0;
  let itemDiscountPaise = 0;
  let taxableTotalPaise = 0;
  let cgstTotalPaise = 0;
  let sgstTotalPaise = 0;
  let igstTotalPaise = 0;

  const hsnMap = new Map<string, {
    hsnSac: string;
    gstRate: number;
    taxablePaise: number;
    cgstPaise: number;
    sgstPaise: number;
    igstPaise: number;
  }>();

  const computedItems: ComputedLineItem[] = (input.items || []).map((item) => {
    const qty = Math.max(0, Number(item.quantity || 0));
    const unitPricePaise = Math.max(0, toPaise(item.unitPrice));
    const discountPct = Math.min(100, Math.max(0, Number(item.discountPercent || 0)));
    const gstRate = isGst ? Math.max(0, Number(item.gstRate || 0)) : 0;
    const taxInclusive = Boolean(item.taxInclusive);

    // Compute gross in paise
    const grossPaise = Math.round(qty * unitPricePaise);
    const discountAmtPaise = Math.round((grossPaise * discountPct) / 100);
    const netAfterDiscountPaise = Math.max(0, grossPaise - discountAmtPaise);

    let baseTaxablePaise = netAfterDiscountPaise;
    let totalTaxPaise = 0;

    if (isGst && gstRate > 0) {
      if (taxInclusive) {
        baseTaxablePaise = Math.round((netAfterDiscountPaise * 100) / (100 + gstRate));
        totalTaxPaise = netAfterDiscountPaise - baseTaxablePaise;
      } else {
        baseTaxablePaise = netAfterDiscountPaise;
        totalTaxPaise = Math.round((baseTaxablePaise * gstRate) / 100);
      }
    }

    let cgstPaise = 0;
    let sgstPaise = 0;
    let igstPaise = 0;
    let cgstRate = 0;
    let sgstRate = 0;
    let igstRate = 0;

    if (isGst && gstRate > 0) {
      if (isInterState) {
        igstRate = gstRate;
        igstPaise = totalTaxPaise;
      } else {
        cgstRate = gstRate / 2;
        sgstRate = gstRate / 2;
        cgstPaise = Math.floor(totalTaxPaise / 2);
        sgstPaise = totalTaxPaise - cgstPaise;
      }
    }

    const lineTotalPaise = baseTaxablePaise + cgstPaise + sgstPaise + igstPaise;

    subtotalPaise += taxInclusive ? baseTaxablePaise + discountAmtPaise : grossPaise;
    itemDiscountPaise += discountAmtPaise;
    taxableTotalPaise += baseTaxablePaise;
    cgstTotalPaise += cgstPaise;
    sgstTotalPaise += sgstPaise;
    igstTotalPaise += igstPaise;

    const hsnKey = `${item.hsnSac || 'N/A'}__${gstRate}`;
    const existing = hsnMap.get(hsnKey) || {
      hsnSac: item.hsnSac || 'N/A',
      gstRate,
      taxablePaise: 0,
      cgstPaise: 0,
      sgstPaise: 0,
      igstPaise: 0,
    };
    existing.taxablePaise += baseTaxablePaise;
    existing.cgstPaise += cgstPaise;
    existing.sgstPaise += sgstPaise;
    existing.igstPaise += igstPaise;
    hsnMap.set(hsnKey, existing);

    return {
      productId: item.productId || null,
      name: item.name,
      code: item.code || '',
      hsnSac: item.hsnSac || '',
      unit: item.unit || 'Nos',
      quantity: qty,
      unitPrice: fromPaise(unitPricePaise),
      discountPercent: discountPct,
      discountAmount: fromPaise(discountAmtPaise),
      taxableValue: fromPaise(baseTaxablePaise),
      gstRate,
      cgstRate,
      sgstRate,
      igstRate,
      cgstAmount: fromPaise(cgstPaise),
      sgstAmount: fromPaise(sgstPaise),
      igstAmount: fromPaise(igstPaise),
      totalTax: fromPaise(totalTaxPaise),
      lineTotal: fromPaise(lineTotalPaise),
      taxInclusive,
    };
  });

  const docDiscountPaise = Math.min(taxableTotalPaise, Math.max(0, toPaise(input.documentDiscountAmount)));

  // If document-level discount is applied, proportionally reduce taxable & taxes
  if (docDiscountPaise > 0 && taxableTotalPaise > 0) {
    const ratio = (taxableTotalPaise - docDiscountPaise) / taxableTotalPaise;
    taxableTotalPaise = taxableTotalPaise - docDiscountPaise;
    cgstTotalPaise = Math.round(cgstTotalPaise * ratio);
    sgstTotalPaise = Math.round(sgstTotalPaise * ratio);
    igstTotalPaise = Math.round(igstTotalPaise * ratio);
  }

  const totalTaxPaise = cgstTotalPaise + sgstTotalPaise + igstTotalPaise;
  const rawGrandPaise = taxableTotalPaise + totalTaxPaise;
  const roundedGrandPaise = input.roundOffEnabled !== false
    ? Math.round(rawGrandPaise / 100) * 100
    : rawGrandPaise;
  const roundOffPaise = roundedGrandPaise - rawGrandPaise;
  const grandTotal = fromPaise(roundedGrandPaise);

  return {
    isGst,
    supplyType,
    subtotal: fromPaise(subtotalPaise),
    itemDiscountTotal: fromPaise(itemDiscountPaise),
    documentDiscount: fromPaise(docDiscountPaise),
    totalDiscount: fromPaise(itemDiscountPaise + docDiscountPaise),
    taxableTotal: fromPaise(taxableTotalPaise),
    cgstTotal: fromPaise(cgstTotalPaise),
    sgstTotal: fromPaise(sgstTotalPaise),
    igstTotal: fromPaise(igstTotalPaise),
    totalTax: fromPaise(totalTaxPaise),
    roundOff: fromPaise(roundOffPaise),
    grandTotal,
    amountInWords: amountToIndianWords(grandTotal),
    items: computedItems,
    taxBreakdowns: Array.from(hsnMap.values()).map((entry) => ({
      hsnSac: entry.hsnSac,
      gstRate: entry.gstRate,
      taxableValue: fromPaise(entry.taxablePaise),
      cgstAmount: fromPaise(entry.cgstPaise),
      sgstAmount: fromPaise(entry.sgstPaise),
      igstAmount: fromPaise(entry.igstPaise),
      totalTax: fromPaise(entry.cgstPaise + entry.sgstPaise + entry.igstPaise),
    })),
  };
}
