import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import bcrypt from 'bcryptjs';
import { DEFAULT_TEMPLATES } from '../shared/defaultTemplates.js';
import { calculateDocumentTaxes } from './taxEngine.js';

const dbPath = path.resolve(process.cwd(), process.env.SQLITE_DB_PATH || './data/billcraft.db');
fs.mkdirSync(path.dirname(dbPath), { recursive: true });

export const db = new DatabaseSync(dbPath);
db.exec('PRAGMA journal_mode = WAL;');
db.exec('PRAGMA foreign_keys = ON;');

export function newId(): string {
  return crypto.randomUUID();
}

export function nowIso(): string {
  return new Date().toISOString();
}

export function initDatabase() {
  db.exec(`
    CREATE TABLE IF NOT EXISTS users (
      id TEXT PRIMARY KEY,
      email TEXT NOT NULL UNIQUE,
      full_name TEXT NOT NULL,
      password_hash TEXT NOT NULL,
      avatar_url TEXT,
      is_active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS refresh_tokens (
      id TEXT PRIMARY KEY,
      user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      token_hash TEXT NOT NULL UNIQUE,
      expires_at TEXT NOT NULL,
      revoked_at TEXT,
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS organizations (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      slug TEXT NOT NULL UNIQUE,
      currency TEXT NOT NULL DEFAULT 'INR',
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS organization_users (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      role TEXT NOT NULL CHECK(role IN ('Owner', 'Admin', 'Staff', 'Viewer')),
      created_at TEXT NOT NULL,
      UNIQUE(organization_id, user_id)
    );

    CREATE TABLE IF NOT EXISTS business_profiles (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL UNIQUE REFERENCES organizations(id) ON DELETE CASCADE,
      business_name TEXT NOT NULL,
      gstin TEXT,
      pan TEXT,
      phone TEXT,
      email TEXT,
      website TEXT,
      address TEXT,
      city TEXT,
      state TEXT NOT NULL DEFAULT 'Gujarat',
      pincode TEXT,
      logo_url TEXT,
      upi_id TEXT,
      bank_details TEXT,
      default_terms TEXT,
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS organization_settings (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL UNIQUE REFERENCES organizations(id) ON DELETE CASCADE,
      invoice_prefix TEXT NOT NULL DEFAULT 'INV',
      quotation_prefix TEXT NOT NULL DEFAULT 'QUO',
      fiscal_year_label TEXT NOT NULL DEFAULT '2026',
      default_gst_enabled INTEGER NOT NULL DEFAULT 1,
      round_off_enabled INTEGER NOT NULL DEFAULT 1,
      whatsapp_country_code TEXT NOT NULL DEFAULT '91',
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS templates (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      name TEXT NOT NULL,
      description TEXT,
      document_type TEXT NOT NULL,
      paper_size TEXT NOT NULL,
      current_version INTEGER NOT NULL DEFAULT 1,
      is_archived INTEGER NOT NULL DEFAULT 0,
      created_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS template_versions (
      id TEXT PRIMARY KEY,
      template_id TEXT NOT NULL REFERENCES templates(id) ON DELETE CASCADE,
      version_number INTEGER NOT NULL,
      paper_config_json TEXT NOT NULL,
      form_fields_json TEXT NOT NULL,
      document_elements_json TEXT NOT NULL,
      bindings_json TEXT NOT NULL,
      styling_json TEXT NOT NULL,
      created_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL,
      UNIQUE(template_id, version_number)
    );

    CREATE TABLE IF NOT EXISTS customers (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      customer_name TEXT NOT NULL,
      business_name TEXT,
      phone TEXT NOT NULL,
      email TEXT,
      gstin TEXT,
      billing_address TEXT,
      shipping_address TEXT,
      state TEXT NOT NULL DEFAULT 'Gujarat',
      pincode TEXT,
      is_archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS customer_addresses (
      id TEXT PRIMARY KEY,
      customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
      address_type TEXT NOT NULL CHECK(address_type IN ('billing', 'shipping')),
      line1 TEXT NOT NULL,
      city TEXT,
      state TEXT,
      pincode TEXT,
      is_default INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS product_categories (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      name TEXT NOT NULL,
      UNIQUE(organization_id, name)
    );

    CREATE TABLE IF NOT EXISTS products (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      category_id TEXT REFERENCES product_categories(id),
      category_name TEXT,
      product_name TEXT NOT NULL,
      product_code TEXT NOT NULL,
      description TEXT,
      hsn_sac TEXT,
      unit TEXT NOT NULL DEFAULT 'Nos',
      price REAL NOT NULL DEFAULT 0,
      gst_rate REAL NOT NULL DEFAULT 18,
      tax_inclusive INTEGER NOT NULL DEFAULT 0,
      is_archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(organization_id, product_code)
    );

    CREATE TABLE IF NOT EXISTS document_sequences (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      doc_kind TEXT NOT NULL,
      prefix TEXT NOT NULL,
      fiscal_year TEXT NOT NULL,
      last_number INTEGER NOT NULL DEFAULT 0,
      UNIQUE(organization_id, doc_kind, fiscal_year)
    );

    CREATE TABLE IF NOT EXISTS invoices (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      customer_id TEXT NOT NULL REFERENCES customers(id),
      template_id TEXT NOT NULL REFERENCES templates(id),
      template_version_id TEXT NOT NULL REFERENCES template_versions(id),
      invoice_number TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('Draft', 'Issued', 'Paid', 'Partially Paid', 'Overdue', 'Cancelled')),
      is_gst INTEGER NOT NULL DEFAULT 1,
      issue_date TEXT NOT NULL,
      due_date TEXT,
      place_of_supply TEXT NOT NULL,
      subtotal REAL NOT NULL DEFAULT 0,
      discount_total REAL NOT NULL DEFAULT 0,
      taxable_total REAL NOT NULL DEFAULT 0,
      cgst_total REAL NOT NULL DEFAULT 0,
      sgst_total REAL NOT NULL DEFAULT 0,
      igst_total REAL NOT NULL DEFAULT 0,
      tax_total REAL NOT NULL DEFAULT 0,
      round_off REAL NOT NULL DEFAULT 0,
      grand_total REAL NOT NULL DEFAULT 0,
      amount_paid REAL NOT NULL DEFAULT 0,
      amount_in_words TEXT,
      custom_fields_json TEXT NOT NULL DEFAULT '{}',
      snapshot_json TEXT NOT NULL,
      notes TEXT,
      source_quotation_id TEXT,
      created_by TEXT REFERENCES users(id),
      issued_at TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(organization_id, invoice_number)
    );

    CREATE TABLE IF NOT EXISTS invoice_items (
      id TEXT PRIMARY KEY,
      invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
      product_id TEXT REFERENCES products(id),
      name TEXT NOT NULL,
      code TEXT,
      hsn_sac TEXT,
      unit TEXT,
      quantity REAL NOT NULL,
      unit_price REAL NOT NULL,
      discount_percent REAL NOT NULL DEFAULT 0,
      discount_amount REAL NOT NULL DEFAULT 0,
      taxable_value REAL NOT NULL,
      gst_rate REAL NOT NULL DEFAULT 0,
      cgst_amount REAL NOT NULL DEFAULT 0,
      sgst_amount REAL NOT NULL DEFAULT 0,
      igst_amount REAL NOT NULL DEFAULT 0,
      total_tax REAL NOT NULL DEFAULT 0,
      line_total REAL NOT NULL,
      tax_inclusive INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS invoice_tax_breakdowns (
      id TEXT PRIMARY KEY,
      invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
      hsn_sac TEXT NOT NULL,
      gst_rate REAL NOT NULL,
      taxable_value REAL NOT NULL,
      cgst_amount REAL NOT NULL DEFAULT 0,
      sgst_amount REAL NOT NULL DEFAULT 0,
      igst_amount REAL NOT NULL DEFAULT 0,
      total_tax REAL NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS quotations (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      customer_id TEXT NOT NULL REFERENCES customers(id),
      template_id TEXT NOT NULL REFERENCES templates(id),
      template_version_id TEXT NOT NULL REFERENCES template_versions(id),
      quotation_number TEXT NOT NULL,
      status TEXT NOT NULL CHECK(status IN ('Draft', 'Sent', 'Accepted', 'Rejected', 'Expired')),
      is_gst INTEGER NOT NULL DEFAULT 1,
      issue_date TEXT NOT NULL,
      valid_until TEXT,
      place_of_supply TEXT NOT NULL,
      subtotal REAL NOT NULL DEFAULT 0,
      discount_total REAL NOT NULL DEFAULT 0,
      taxable_total REAL NOT NULL DEFAULT 0,
      cgst_total REAL NOT NULL DEFAULT 0,
      sgst_total REAL NOT NULL DEFAULT 0,
      igst_total REAL NOT NULL DEFAULT 0,
      tax_total REAL NOT NULL DEFAULT 0,
      round_off REAL NOT NULL DEFAULT 0,
      grand_total REAL NOT NULL DEFAULT 0,
      amount_in_words TEXT,
      custom_fields_json TEXT NOT NULL DEFAULT '{}',
      snapshot_json TEXT NOT NULL,
      converted_invoice_id TEXT,
      created_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(organization_id, quotation_number)
    );

    CREATE TABLE IF NOT EXISTS quotation_items (
      id TEXT PRIMARY KEY,
      quotation_id TEXT NOT NULL REFERENCES quotations(id) ON DELETE CASCADE,
      product_id TEXT REFERENCES products(id),
      name TEXT NOT NULL,
      code TEXT,
      hsn_sac TEXT,
      unit TEXT,
      quantity REAL NOT NULL,
      unit_price REAL NOT NULL,
      discount_percent REAL NOT NULL DEFAULT 0,
      discount_amount REAL NOT NULL DEFAULT 0,
      taxable_value REAL NOT NULL,
      gst_rate REAL NOT NULL DEFAULT 0,
      cgst_amount REAL NOT NULL DEFAULT 0,
      sgst_amount REAL NOT NULL DEFAULT 0,
      igst_amount REAL NOT NULL DEFAULT 0,
      total_tax REAL NOT NULL DEFAULT 0,
      line_total REAL NOT NULL,
      tax_inclusive INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS document_files (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      document_kind TEXT NOT NULL CHECK(document_kind IN ('invoice', 'quotation')),
      document_id TEXT NOT NULL,
      document_number TEXT NOT NULL,
      storage_driver TEXT NOT NULL DEFAULT 'local',
      storage_key TEXT NOT NULL,
      file_name TEXT NOT NULL,
      mime_type TEXT NOT NULL DEFAULT 'application/pdf',
      size_bytes INTEGER NOT NULL DEFAULT 0,
      created_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS document_shares (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      document_kind TEXT NOT NULL CHECK(document_kind IN ('invoice', 'quotation')),
      document_id TEXT NOT NULL,
      channel TEXT NOT NULL,
      recipient_phone TEXT,
      message_preview TEXT,
      shared_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS audit_logs (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      user_id TEXT REFERENCES users(id),
      action TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      entity_id TEXT,
      metadata_json TEXT NOT NULL DEFAULT '{}',
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS form_attachments (
      id TEXT PRIMARY KEY,
      organization_id TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
      storage_driver TEXT NOT NULL DEFAULT 'local',
      storage_key TEXT NOT NULL,
      original_name TEXT NOT NULL,
      mime_type TEXT NOT NULL,
      size_bytes INTEGER NOT NULL DEFAULT 0,
      kind TEXT NOT NULL DEFAULT 'attachment',
      created_by TEXT REFERENCES users(id),
      created_at TEXT NOT NULL
    );

    CREATE INDEX IF NOT EXISTS idx_templates_org ON templates(organization_id);
    CREATE INDEX IF NOT EXISTS idx_customers_org ON customers(organization_id);
    CREATE INDEX IF NOT EXISTS idx_products_org ON products(organization_id);
    CREATE INDEX IF NOT EXISTS idx_invoices_org ON invoices(organization_id);
    CREATE INDEX IF NOT EXISTS idx_quotations_org ON quotations(organization_id);
    CREATE INDEX IF NOT EXISTS idx_audit_org ON audit_logs(organization_id);
    CREATE INDEX IF NOT EXISTS idx_form_attachments_org ON form_attachments(organization_id);
  `);

  seedDemoData();
}

function seedDemoData() {
  const existingUser = db.prepare('SELECT id FROM users LIMIT 1').get();
  if (existingUser) return;

  const ts = nowIso();
  const ownerId = newId();
  const adminId = newId();
  const staffId = newId();
  const viewerId = newId();

  const ownerHash = bcrypt.hashSync('BillCraft@2026', 10);
  const memberHash = bcrypt.hashSync('Member@2026', 10);

  const insertUser = db.prepare(
    'INSERT INTO users (id, email, full_name, password_hash, avatar_url, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)'
  );
  insertUser.run(ownerId, 'rajesh@shreeenterprises.in', 'Rajesh Patel', ownerHash, '/src/assets/images/avatar_business_owner_1794545385364.jpg', ts, ts);
  insertUser.run(adminId, 'priya@shreeenterprises.in', 'Priya Mehta', memberHash, null, ts, ts);
  insertUser.run(staffId, 'amit@shreeenterprises.in', 'Amit Shah', memberHash, null, ts, ts);
  insertUser.run(viewerId, 'neha@shreeenterprises.in', 'Neha Desai', memberHash, null, ts, ts);

  const orgId = 'org-shree-enterprises';
  const org2Id = 'org-apex-retail';
  db.prepare('INSERT INTO organizations (id, name, slug, currency, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)')
    .run(orgId, 'Shree Enterprises', 'shree-enterprises', 'INR', ts, ts);
  db.prepare('INSERT INTO organizations (id, name, slug, currency, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)')
    .run(org2Id, 'Apex Retail Surat', 'apex-retail-surat', 'INR', ts, ts);

  const insertOrgUser = db.prepare('INSERT INTO organization_users (id, organization_id, user_id, role, created_at) VALUES (?, ?, ?, ?, ?)');
  insertOrgUser.run(newId(), orgId, ownerId, 'Owner', ts);
  insertOrgUser.run(newId(), orgId, adminId, 'Admin', ts);
  insertOrgUser.run(newId(), orgId, staffId, 'Staff', ts);
  insertOrgUser.run(newId(), orgId, viewerId, 'Viewer', ts);
  insertOrgUser.run(newId(), org2Id, ownerId, 'Owner', ts);

  const insertProfile = db.prepare(`
    INSERT INTO business_profiles (
      id, organization_id, business_name, gstin, pan, phone, email, website,
      address, city, state, pincode, logo_url, upi_id, bank_details, default_terms, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `);
  insertProfile.run(
    newId(),
    orgId,
    'Shree Enterprises',
    '24AABCS1429B1Z5 (Demo)',
    'AABCS1429B',
    '+91 98250 11223',
    'billing@shreeenterprises.in',
    'https://shreeenterprises.example.in',
    '402 Textile & Commercial Hub, Ring Road, Surat, Gujarat 395002',
    'Surat',
    'Gujarat',
    '395002',
    '/src/assets/images/shree_enterprises_logo_1794545384963.jpg',
    'shreeenterprises@upi',
    'HDFC Bank · Ring Road Surat · A/C 50200044112290 · IFSC HDFC0000251',
    '1. Goods once sold will not be taken back.\n2. Payment due within 15 days from invoice date.\n3. Subject to Surat, Gujarat jurisdiction.',
    ts
  );
  insertProfile.run(
    newId(),
    org2Id,
    'Apex Retail Surat',
    '24AAACA9871K1Z2 (Demo)',
    'AAACA9871K',
    '+91 98251 77889',
    'accounts@apexretail.in',
    '',
    '18 Ghod Dod Road, Athwa, Surat, Gujarat 395007',
    'Surat',
    'Gujarat',
    '395007',
    '/src/assets/images/shree_enterprises_logo_1794545384963.jpg',
    'apexretail@upi',
    'ICICI Bank · Athwa Surat · IFSC ICIC0000051',
    'Thank you for shopping with Apex Retail Surat.',
    ts
  );

  db.prepare(`
    INSERT INTO organization_settings (
      id, organization_id, invoice_prefix, quotation_prefix, fiscal_year_label,
      default_gst_enabled, round_off_enabled, whatsapp_country_code, updated_at
    ) VALUES (?, ?, 'INV', 'QUO', '2026', 1, 1, '91', ?)
  `).run(newId(), orgId, ts);
  db.prepare(`
    INSERT INTO organization_settings (
      id, organization_id, invoice_prefix, quotation_prefix, fiscal_year_label,
      default_gst_enabled, round_off_enabled, whatsapp_country_code, updated_at
    ) VALUES (?, ?, 'APX', 'QTN', '2026', 1, 1, '91', ?)
  `).run(newId(), org2Id, ts);

  // Seed default 6 templates for Shree Enterprises
  const templateIds: Record<string, { templateId: string; versionId: string }> = {};
  for (const tpl of DEFAULT_TEMPLATES) {
    const versionId = newId();
    db.prepare(`
      INSERT INTO templates (
        id, organization_id, name, description, document_type, paper_size,
        current_version, is_archived, created_by, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
    `).run(tpl.id, orgId, tpl.name, tpl.description, tpl.documentType, tpl.paperConfig.size, ownerId, ts, ts);

    db.prepare(`
      INSERT INTO template_versions (
        id, template_id, version_number, paper_config_json, form_fields_json,
        document_elements_json, bindings_json, styling_json, created_by, created_at
      ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      versionId,
      tpl.id,
      JSON.stringify(tpl.paperConfig),
      JSON.stringify(tpl.formFields),
      JSON.stringify(tpl.documentElements),
      JSON.stringify(tpl.bindings),
      JSON.stringify(tpl.styling),
      ownerId,
      ts
    );

    templateIds[tpl.documentType] = { templateId: tpl.id, versionId };
  }

  // Also seed 1 default template for Apex Retail
  const apexTpl = DEFAULT_TEMPLATES[0];
  const apexTplId = newId();
  const apexVerId = newId();
  db.prepare(`
    INSERT INTO templates (id, organization_id, name, description, document_type, paper_size, current_version, is_archived, created_by, created_at, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
  `).run(apexTplId, org2Id, apexTpl.name, apexTpl.description, apexTpl.documentType, apexTpl.paperConfig.size, ownerId, ts, ts);
  db.prepare(`
    INSERT INTO template_versions (id, template_id, version_number, paper_config_json, form_fields_json, document_elements_json, bindings_json, styling_json, created_by, created_at)
    VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    apexVerId,
    apexTplId,
    JSON.stringify(apexTpl.paperConfig),
    JSON.stringify(apexTpl.formFields),
    JSON.stringify(apexTpl.documentElements),
    JSON.stringify(apexTpl.bindings),
    JSON.stringify(apexTpl.styling),
    ownerId,
    ts
  );

  // Seed Customers (Shree Enterprises)
  const customers = [
    {
      id: 'cust-patel-traders',
      customer_name: 'Kiran Patel',
      business_name: 'Patel Traders',
      phone: '+91 98791 44556',
      email: 'accounts@pateltraders.in',
      gstin: '24AAACP1092D1Z9 (Demo)',
      billing_address: '14 APMC Market Yard, Navsari, Gujarat 396445',
      shipping_address: '14 APMC Market Yard, Navsari, Gujarat 396445',
      state: 'Gujarat',
      pincode: '396445',
    },
    {
      id: 'cust-royal-garments',
      customer_name: 'Salim Mansuri',
      business_name: 'Royal Garments',
      phone: '+91 98254 88321',
      email: 'billing@royalgarments.in',
      gstin: '24AABCR4412M1Z3 (Demo)',
      billing_address: '205 Textile Tower, Sahara Darwaja, Surat, Gujarat 395003',
      shipping_address: 'Plot 42 GIDC Pandesara, Surat, Gujarat 394221',
      state: 'Gujarat',
      pincode: '395003',
    },
    {
      id: 'cust-sunrise-electronics',
      customer_name: 'Vikram Joshi',
      business_name: 'Sunrise Electronics',
      phone: '+91 98201 55412',
      email: 'finance@sunriseelectronics.in',
      gstin: '27AAACS8810L1Z7 (Demo)',
      billing_address: '88 Lamington Road, Grant Road East, Mumbai, Maharashtra 400007',
      shipping_address: '88 Lamington Road, Grant Road East, Mumbai, Maharashtra 400007',
      state: 'Maharashtra',
      pincode: '400007',
    },
    {
      id: 'cust-krishna-enterprises',
      customer_name: 'Mahesh Desai',
      business_name: 'Krishna Enterprises',
      phone: '+91 99099 22310',
      email: 'orders@krishnaent.in',
      gstin: '24AABCK7721Q1Z1 (Demo)',
      billing_address: '712 Alkapuri Arcade, R C Dutt Road, Vadodara, Gujarat 390007',
      shipping_address: '712 Alkapuri Arcade, R C Dutt Road, Vadodara, Gujarat 390007',
      state: 'Gujarat',
      pincode: '390007',
    },
  ];

  const insertCustomer = db.prepare(`
    INSERT INTO customers (
      id, organization_id, customer_name, business_name, phone, email, gstin,
      billing_address, shipping_address, state, pincode, is_archived, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
  `);
  const insertCustAddr = db.prepare(`
    INSERT INTO customer_addresses (id, customer_id, address_type, line1, city, state, pincode, is_default)
    VALUES (?, ?, ?, ?, ?, ?, ?, 1)
  `);

  for (const c of customers) {
    insertCustomer.run(
      c.id, orgId, c.customer_name, c.business_name, c.phone, c.email, c.gstin,
      c.billing_address, c.shipping_address, c.state, c.pincode, ts, ts
    );
    insertCustAddr.run(newId(), c.id, 'billing', c.billing_address, '', c.state, c.pincode);
    insertCustAddr.run(newId(), c.id, 'shipping', c.shipping_address, '', c.state, c.pincode);
  }

  // Seed Product Categories & Products
  const categories = ['Office Furniture', 'IT Hardware', 'Peripherals', 'Professional Services'];
  const catIds: Record<string, string> = {};
  for (const cat of categories) {
    const cid = newId();
    catIds[cat] = cid;
    db.prepare('INSERT INTO product_categories (id, organization_id, name) VALUES (?, ?, ?)').run(cid, orgId, cat);
  }

  const products = [
    { id: 'prod-office-chair', name: 'Office Chair', code: 'FUR-CHR-01', desc: 'Ergonomic mesh high-back executive office chair', hsn: '9401', unit: 'Nos', price: 4500, gst: 18, cat: 'Office Furniture' },
    { id: 'prod-computer-table', name: 'Computer Table', code: 'FUR-TBL-02', desc: 'Engineered wood 4ft workstation desk with cable tray', hsn: '9403', unit: 'Nos', price: 6000, gst: 18, cat: 'Office Furniture' },
    { id: 'prod-led-monitor', name: 'LED Monitor', code: 'IT-MON-24', desc: '24-inch Full HD IPS anti-glare business monitor', hsn: '8528', unit: 'Nos', price: 9500, gst: 18, cat: 'IT Hardware' },
    { id: 'prod-keyboard', name: 'Keyboard', code: 'PER-KBD-01', desc: 'Spill-resistant wired USB mechanical-feel office keyboard', hsn: '8471', unit: 'Nos', price: 800, gst: 18, cat: 'Peripherals' },
    { id: 'prod-toner', name: 'Laser Printer Toner', code: 'SUP-TNR-88', desc: 'High-yield black laser toner cartridge (2,500 pages)', hsn: '8443', unit: 'Box', price: 2200, gst: 12, cat: 'Peripherals' },
    { id: 'prod-setup-svc', name: 'Workstation Installation Service', code: 'SVC-INS-01', desc: 'On-site office desk & IT workstation setup', hsn: '9987', unit: 'Visit', price: 3500, gst: 18, cat: 'Professional Services' },
  ];

  const insertProduct = db.prepare(`
    INSERT INTO products (
      id, organization_id, category_id, category_name, product_name, product_code,
      description, hsn_sac, unit, price, gst_rate, tax_inclusive, is_archived, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
  `);
  for (const p of products) {
    insertProduct.run(
      p.id, orgId, catIds[p.cat], p.cat, p.name, p.code, p.desc, p.hsn, p.unit, p.price, p.gst, ts, ts
    );
  }

  // Helper to seed realistic historical invoices & quotations
  const bizProfile = db.prepare('SELECT * FROM business_profiles WHERE organization_id = ?').get(orgId) as any;

  const seedInvoices = [
    {
      num: 'INV-2026-0001',
      custId: 'cust-patel-traders',
      status: 'Paid',
      paidRatio: 1,
      issueDate: '2026-07-14',
      dueDate: '2026-07-29',
      items: [
        { prod: products[0], qty: 4 },
        { prod: products[1], qty: 2 },
      ],
    },
    {
      num: 'INV-2026-0002',
      custId: 'cust-royal-garments',
      status: 'Paid',
      paidRatio: 1,
      issueDate: '2026-08-21',
      dueDate: '2026-09-05',
      items: [
        { prod: products[2], qty: 3 },
        { prod: products[3], qty: 6 },
      ],
    },
    {
      num: 'INV-2026-0003',
      custId: 'cust-sunrise-electronics', // Maharashtra -> triggers IGST!
      status: 'Issued',
      paidRatio: 0,
      issueDate: '2026-09-18',
      dueDate: '2026-10-03',
      items: [
        { prod: products[2], qty: 5 },
        { prod: products[3], qty: 10 },
      ],
    },
    {
      num: 'INV-2026-0004',
      custId: 'cust-krishna-enterprises',
      status: 'Overdue',
      paidRatio: 0.4,
      issueDate: '2026-10-04',
      dueDate: '2026-10-19',
      items: [
        { prod: products[0], qty: 6 },
        { prod: products[1], qty: 4 },
        { prod: products[5], qty: 1 },
      ],
    },
    {
      num: 'INV-2026-0005',
      custId: 'cust-patel-traders',
      status: 'Paid',
      paidRatio: 1,
      issueDate: '2026-11-02',
      dueDate: '2026-11-17',
      items: [
        { prod: products[2], qty: 2 },
        { prod: products[4], qty: 4 },
      ],
    },
    {
      num: 'INV-2026-0006',
      custId: 'cust-royal-garments',
      status: 'Issued',
      paidRatio: 0,
      issueDate: '2026-11-10',
      dueDate: '2026-11-25',
      items: [
        { prod: products[0], qty: 2 },
        { prod: products[3], qty: 5 },
      ],
    },
  ];

  const tplGst = templateIds['gst_invoice'];
  for (const inv of seedInvoices) {
    const cust = customers.find((c) => c.id === inv.custId)!;
    const calc = calculateDocumentTaxes({
      isGst: true,
      businessState: bizProfile.state,
      placeOfSupply: cust.state,
      items: inv.items.map((x) => ({
        productId: x.prod.id,
        name: x.prod.name,
        code: x.prod.code,
        hsnSac: x.prod.hsn,
        unit: x.prod.unit,
        quantity: x.qty,
        unitPrice: x.prod.price,
        gstRate: x.prod.gst,
        discountPercent: 0,
        taxInclusive: false,
      })),
    });
    const invId = newId();
    const customFields = {
      reference_number: `PO-${inv.num.slice(-4)}`,
      payment_mode: inv.status === 'Paid' ? 'NEFT / Bank Transfer' : '30 Days Credit',
      delivery_notes: 'Dispatched via Shree Maruti Courier.',
    };
    const snapshot = {
      business: {
        businessName: bizProfile.business_name,
        gstin: bizProfile.gstin,
        phone: bizProfile.phone,
        email: bizProfile.email,
        address: bizProfile.address,
        state: bizProfile.state,
        logoUrl: bizProfile.logo_url,
        upiId: bizProfile.upi_id,
        defaultTerms: bizProfile.default_terms,
      },
      customer: {
        id: cust.id,
        customerName: cust.business_name,
        contactName: cust.customer_name,
        phone: cust.phone,
        email: cust.email,
        gstin: cust.gstin,
        billingAddress: cust.billing_address,
        state: cust.state,
      },
      meta: {
        issueDate: inv.issueDate,
        dueDate: inv.dueDate,
        placeOfSupply: cust.state,
        paymentMode: customFields.payment_mode,
        referenceNumber: customFields.reference_number,
        termsAndConditions: bizProfile.default_terms,
      },
      customFields,
      items: calc.items,
      totals: calc,
      taxBreakdowns: calc.taxBreakdowns,
      isGst: true,
    };

    const amountPaid = Math.round(calc.grandTotal * inv.paidRatio * 100) / 100;

    db.prepare(`
      INSERT INTO invoices (
        id, organization_id, customer_id, template_id, template_version_id,
        invoice_number, status, is_gst, issue_date, due_date, place_of_supply,
        subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total,
        tax_total, round_off, grand_total, amount_paid, amount_in_words,
        custom_fields_json, snapshot_json, notes, created_by, issued_at, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      invId, orgId, cust.id, tplGst.templateId, tplGst.versionId,
      inv.num, inv.status, inv.issueDate, inv.dueDate, cust.state,
      calc.subtotal, calc.totalDiscount, calc.taxableTotal, calc.cgstTotal, calc.sgstTotal, calc.igstTotal,
      calc.totalTax, calc.roundOff, calc.grandTotal, amountPaid, calc.amountInWords,
      JSON.stringify(customFields), JSON.stringify(snapshot), '', ownerId, inv.issueDate + 'T10:00:00Z', ts, ts
    );

    for (const item of calc.items) {
      db.prepare(`
        INSERT INTO invoice_items (
          id, invoice_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
          discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
          igst_amount, total_tax, line_total, tax_inclusive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
      `).run(
        newId(), invId, item.productId, item.name, item.code, item.hsnSac, item.unit,
        item.quantity, item.unitPrice, item.discountPercent, item.discountAmount,
        item.taxableValue, item.gstRate, item.cgstAmount, item.sgstAmount, item.igstAmount,
        item.totalTax, item.lineTotal
      );
    }
    for (const tb of calc.taxBreakdowns) {
      db.prepare(`
        INSERT INTO invoice_tax_breakdowns (
          id, invoice_id, hsn_sac, gst_rate, taxable_value, cgst_amount, sgst_amount, igst_amount, total_tax
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(newId(), invId, tb.hsnSac, tb.gstRate, tb.taxableValue, tb.cgstAmount, tb.sgstAmount, tb.igstAmount, tb.totalTax);
    }
  }

  db.prepare(`
    INSERT INTO document_sequences (id, organization_id, doc_kind, prefix, fiscal_year, last_number)
    VALUES (?, ?, 'invoice', 'INV', '2026', 6)
  `).run(newId(), orgId);

  // Seed 3 Quotations
  const tplQuo = templateIds['quotation'];
  const seedQuotes = [
    {
      num: 'QUO-2026-0001',
      custId: 'cust-krishna-enterprises',
      status: 'Accepted',
      issueDate: '2026-10-28',
      validUntil: '2026-11-15',
      items: [
        { prod: products[0], qty: 8 },
        { prod: products[1], qty: 8 },
      ],
    },
    {
      num: 'QUO-2026-0002',
      custId: 'cust-sunrise-electronics',
      status: 'Sent',
      issueDate: '2026-11-06',
      validUntil: '2026-11-21',
      items: [
        { prod: products[2], qty: 10 },
        { prod: products[3], qty: 10 },
      ],
    },
    {
      num: 'QUO-2026-0003',
      custId: 'cust-royal-garments',
      status: 'Draft',
      issueDate: '2026-11-11',
      validUntil: '2026-11-26',
      items: [
        { prod: products[0], qty: 4 },
      ],
    },
  ];

  for (const q of seedQuotes) {
    const cust = customers.find((c) => c.id === q.custId)!;
    const calc = calculateDocumentTaxes({
      isGst: true,
      businessState: bizProfile.state,
      placeOfSupply: cust.state,
      items: q.items.map((x) => ({
        productId: x.prod.id,
        name: x.prod.name,
        code: x.prod.code,
        hsnSac: x.prod.hsn,
        unit: x.prod.unit,
        quantity: x.qty,
        unitPrice: x.prod.price,
        gstRate: x.prod.gst,
      })),
    });
    const qId = newId();
    const customFields = { reference_number: `RFQ-${q.num.slice(-3)}`, payment_mode: '50% Advance', validity_days: 15 };
    const snapshot = {
      business: {
        businessName: bizProfile.business_name,
        gstin: bizProfile.gstin,
        phone: bizProfile.phone,
        email: bizProfile.email,
        address: bizProfile.address,
        state: bizProfile.state,
        logoUrl: bizProfile.logo_url,
        defaultTerms: bizProfile.default_terms,
      },
      customer: {
        id: cust.id,
        customerName: cust.business_name,
        contactName: cust.customer_name,
        phone: cust.phone,
        email: cust.email,
        gstin: cust.gstin,
        billingAddress: cust.billing_address,
        state: cust.state,
      },
      meta: {
        issueDate: q.issueDate,
        validUntil: q.validUntil,
        placeOfSupply: cust.state,
        paymentMode: customFields.payment_mode,
        referenceNumber: customFields.reference_number,
        termsAndConditions: bizProfile.default_terms,
      },
      customFields,
      items: calc.items,
      totals: calc,
      taxBreakdowns: calc.taxBreakdowns,
      isGst: true,
    };

    db.prepare(`
      INSERT INTO quotations (
        id, organization_id, customer_id, template_id, template_version_id,
        quotation_number, status, is_gst, issue_date, valid_until, place_of_supply,
        subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total,
        tax_total, round_off, grand_total, amount_in_words, custom_fields_json,
        snapshot_json, created_by, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      qId, orgId, cust.id, tplQuo.templateId, tplQuo.versionId,
      q.num, q.status, q.issueDate, q.validUntil, cust.state,
      calc.subtotal, calc.totalDiscount, calc.taxableTotal, calc.cgstTotal, calc.sgstTotal, calc.igstTotal,
      calc.totalTax, calc.roundOff, calc.grandTotal, calc.amountInWords,
      JSON.stringify(customFields), JSON.stringify(snapshot), ownerId, ts, ts
    );
    for (const item of calc.items) {
      db.prepare(`
        INSERT INTO quotation_items (
          id, quotation_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
          discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
          igst_amount, total_tax, line_total, tax_inclusive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
      `).run(
        newId(), qId, item.productId, item.name, item.code, item.hsnSac, item.unit,
        item.quantity, item.unitPrice, item.discountPercent, item.discountAmount,
        item.taxableValue, item.gstRate, item.cgstAmount, item.sgstAmount, item.igstAmount,
        item.totalTax, item.lineTotal
      );
    }
  }

  db.prepare(`
    INSERT INTO document_sequences (id, organization_id, doc_kind, prefix, fiscal_year, last_number)
    VALUES (?, ?, 'quotation', 'QUO', '2026', 3)
  `).run(newId(), orgId);

  // Seed Audit Logs
  const auditEntries = [
    ['INV-2026-0006', 'invoice.issued', 'invoice', 'Issued invoice INV-2026-0006 to Royal Garments'],
    ['QUO-2026-0001', 'quotation.accepted', 'quotation', 'Quotation QUO-2026-0001 marked Accepted by Krishna Enterprises'],
    ['tpl-gst-invoice', 'template.created', 'template', 'Initialized GST Tax Invoice (Standard A4) v1'],
    ['INV-2026-0005', 'invoice.paid', 'invoice', 'Recorded full payment for INV-2026-0005 (Patel Traders)'],
  ];
  for (const [eid, action, etype, summary] of auditEntries) {
    db.prepare(`
      INSERT INTO audit_logs (id, organization_id, user_id, action, entity_type, entity_id, metadata_json, created_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    `).run(newId(), orgId, ownerId, action, etype, eid, JSON.stringify({ summary }), ts);
  }
}
