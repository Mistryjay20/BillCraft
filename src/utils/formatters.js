import { format, parseISO, isValid } from 'date-fns';

export function formatINR(value) {
  const num = Number(value || 0);
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatCurrency(value, currency = 'INR') {
  const num = Number(value || 0);
  const code = (currency || 'INR').toUpperCase();
  const locale = code === 'INR' ? 'en-IN' : 'en-US';
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: code,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export function formatDate(value, pattern = 'dd MMM yyyy') {
  if (!value) return '—';
  try {
    const parsed = typeof value === 'string' ? parseISO(value) : new Date(value);
    if (!isValid(parsed)) return String(value);
    return format(parsed, pattern);
  } catch {
    return String(value);
  }
}

export const INDIAN_STATE_CATALOG = [
  { name: 'Jammu and Kashmir', code: '01' },
  { name: 'Himachal Pradesh', code: '02' },
  { name: 'Punjab', code: '03' },
  { name: 'Chandigarh', code: '04' },
  { name: 'Uttarakhand', code: '05' },
  { name: 'Haryana', code: '06' },
  { name: 'Delhi', code: '07' },
  { name: 'Rajasthan', code: '08' },
  { name: 'Uttar Pradesh', code: '09' },
  { name: 'Bihar', code: '10' },
  { name: 'Sikkim', code: '11' },
  { name: 'Arunachal Pradesh', code: '12' },
  { name: 'Nagaland', code: '13' },
  { name: 'Manipur', code: '14' },
  { name: 'Mizoram', code: '15' },
  { name: 'Tripura', code: '16' },
  { name: 'Meghalaya', code: '17' },
  { name: 'Assam', code: '18' },
  { name: 'West Bengal', code: '19' },
  { name: 'Jharkhand', code: '20' },
  { name: 'Odisha', code: '21' },
  { name: 'Chhattisgarh', code: '22' },
  { name: 'Madhya Pradesh', code: '23' },
  { name: 'Gujarat', code: '24' },
  { name: 'Dadra and Nagar Haveli and Daman and Diu', code: '26' },
  { name: 'Maharashtra', code: '27' },
  { name: 'Karnataka', code: '29' },
  { name: 'Goa', code: '30' },
  { name: 'Lakshadweep', code: '31' },
  { name: 'Kerala', code: '32' },
  { name: 'Tamil Nadu', code: '33' },
  { name: 'Puducherry', code: '34' },
  { name: 'Andaman and Nicobar Islands', code: '35' },
  { name: 'Telangana', code: '36' },
  { name: 'Andhra Pradesh', code: '37' },
  { name: 'Ladakh', code: '38' },
  { name: 'Other Territory', code: '97' },
];

export const INDIAN_STATES = INDIAN_STATE_CATALOG.map((s) => s.name);

export function stripStateCodeSuffix(stateName) {
  return String(stateName || '').replace(/\s*\(\d{2}\)\s*$/, '').trim();
}

export function getStateCode(stateName) {
  const clean = stripStateCodeSuffix(stateName).toLowerCase();
  const found = INDIAN_STATE_CATALOG.find((s) => s.name.toLowerCase() === clean);
  return found ? found.code : '';
}

export const GSTIN_REGEX = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$/;
export const PAN_REGEX = /^[A-Z]{5}[0-9]{4}[A-Z]{1}$/;
export const PINCODE_REGEX = /^[1-9][0-9]{5}$/;
export const HSN_SAC_REGEX = /^[0-9]{4,8}$/;

export function isValidGstin(gstin) {
  if (!gstin) return true;
  const clean = String(gstin).trim().toUpperCase();
  if (!GSTIN_REGEX.test(clean)) return false;
  return INDIAN_STATE_CATALOG.some((s) => s.code === clean.slice(0, 2));
}

export function isValidPan(pan) {
  if (!pan) return true;
  return PAN_REGEX.test(String(pan).trim().toUpperCase());
}

export function isValidPincode(pin) {
  if (!pin) return true;
  return PINCODE_REGEX.test(String(pin).trim());
}

export function isValidHsnSac(code) {
  if (!code) return true;
  return HSN_SAC_REGEX.test(String(code).trim());
}

export const STANDARD_GST_RATES = [0, 0.25, 3, 5, 12, 18, 28];

export const BUSINESS_TYPES = [
  'Proprietorship',
  'Partnership',
  'LLP',
  'Private Limited',
  'Public Limited',
  'OPC',
  'HUF',
  'Trust / NGO',
];

export const CUSTOMER_TYPES = ['Business', 'Individual'];

export const GST_REGISTRATION_TYPES = [
  'Regular',
  'Composition',
  'Unregistered',
  'Consumer',
  'SEZ',
  'Overseas',
];

export const PAYMENT_TERMS_OPTIONS = [
  { label: 'Due on Receipt', days: 0 },
  { label: 'Net 7', days: 7 },
  { label: 'Net 15', days: 15 },
  { label: 'Net 30', days: 30 },
  { label: 'Net 45', days: 45 },
  { label: 'Net 60', days: 60 },
];

export const PRODUCT_UNITS = ['Nos', 'Pcs', 'Box', 'Set', 'Kg', 'Gm', 'Ltr', 'Mtr', 'SqFt', 'Pack'];
export const SERVICE_UNITS = ['Hrs', 'Days', 'Month', 'Visit', 'Project', 'Session', 'License'];
export const CURRENCIES = ['INR', 'USD', 'EUR', 'GBP', 'AED', 'SGD'];

export const STATUS_META = {
  Active: { color: 'text-[#16A34A]', dot: 'bg-[#16A34A]', label: 'Active' },
  Archived: { color: 'text-[#64748B]', dot: 'bg-[#94A3B8]', label: 'Archived' },
  Paid: { color: 'text-[#16A34A]', dot: 'bg-[#16A34A]', label: 'Paid' },
  Posted: { color: 'text-[#16A34A]', dot: 'bg-[#16A34A]', label: 'Posted' },
  Accepted: { color: 'text-[#16A34A]', dot: 'bg-[#16A34A]', label: 'Accepted' },
  Issued: { color: 'text-[#2563EB]', dot: 'bg-[#2563EB]', label: 'Issued' },
  Unpaid: { color: 'text-[#2563EB]', dot: 'bg-[#2563EB]', label: 'Unpaid' },
  Sent: { color: 'text-[#2563EB]', dot: 'bg-[#2563EB]', label: 'Sent' },
  Logged: { color: 'text-[#2563EB]', dot: 'bg-[#2563EB]', label: 'Logged' },
  'Partially Paid': { color: 'text-[#D97706]', dot: 'bg-[#D97706]', label: 'Partially Paid' },
  Draft: { color: 'text-[#64748B]', dot: 'bg-[#94A3B8]', label: 'Draft' },
  Overdue: { color: 'text-[#DC2626]', dot: 'bg-[#DC2626]', label: 'Overdue' },
  Rejected: { color: 'text-[#DC2626]', dot: 'bg-[#DC2626]', label: 'Rejected' },
  Cancelled: { color: 'text-[#DC2626]', dot: 'bg-[#DC2626]', label: 'Cancelled' },
  Revoked: { color: 'text-[#DC2626]', dot: 'bg-[#DC2626]', label: 'Revoked' },
  Reversed: { color: 'text-[#64748B]', dot: 'bg-[#94A3B8]', label: 'Reversed' },
  Expired: { color: 'text-[#D97706]', dot: 'bg-[#D97706]', label: 'Expired' },
  'Converted to Invoice': { color: 'text-[#059669]', dot: 'bg-[#059669]', label: 'Converted to Invoice' },
  ChangesRequested: { color: 'text-[#D97706]', dot: 'bg-[#D97706]', label: 'Changes Requested' },
  'Changes Requested': { color: 'text-[#D97706]', dot: 'bg-[#D97706]', label: 'Changes Requested' },
};
