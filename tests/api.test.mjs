import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import express from 'express';

// Configure isolated test DB and storage before importing server modules
const testDbFile = path.resolve(process.cwd(), './data/test-billcraft-api.db');
const testStorageDir = path.resolve(process.cwd(), './storage/test-api-files');
if (fs.existsSync(testDbFile)) fs.unlinkSync(testDbFile);
if (fs.existsSync(testStorageDir)) fs.rmSync(testStorageDir, { recursive: true, force: true });

process.env.SQLITE_DB_PATH = testDbFile;
process.env.LOCAL_STORAGE_DIR = testStorageDir;

const { initDatabase, db } = await import('../server/db.js');
const { createApiV1Router } = await import('../server/routes.js');

initDatabase();

const app = express();
app.use(express.json({ limit: '10mb' }));
app.use('/api/v1', createApiV1Router());

const server = await new Promise((resolve) => {
  const s = app.listen(0, '127.0.0.1', () => resolve(s));
});

const address = server.address();
const BASE = `http://127.0.0.1:${address.port}/api/v1`;

async function request(method, pathname, { token, orgId, body } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (orgId) headers['X-Organization-Id'] = orgId;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  const res = await fetch(`${BASE}${pathname}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/pdf')
    ? Buffer.from(await res.arrayBuffer())
    : contentType.includes('application/json')
      ? await res.json()
      : await res.text();

  return { status: res.status, headers: res.headers, data };
}

let passed = 0;
async function test(name, fn) {
  try {
    await fn();
    passed += 1;
    console.log(`PASS: ${name}`);
  } catch (err) {
    console.error(`FAIL: ${name}`, err);
    throw err;
  }
}

try {
  let accessToken = '';
  let refreshToken = '';
  let primaryOrgId = '';
  let secondaryOrgId = '';
  let createdTemplateId = '';
  let createdCustomerId = '';
  let createdProductId = '';
  let createdInvoiceId = '';
  let createdQuotationId = '';

  await test('Health and DB health endpoints respond OK', async () => {
    const res = await request('GET', '/health');
    assert.equal(res.status, 200);
    assert.equal(res.data.status, 'ok');
    assert.equal(res.data.storageDriver, 'local');

    const dbRes = await request('GET', '/health/db');
    assert.equal(dbRes.status, 200);
    assert.equal(dbRes.data.status, 'ok');
    assert.equal(dbRes.data.dialect, 'sqlite');
  });

  await test('Auth login succeeds with demo Shree Enterprises user and issues JWT + orgs', async () => {
    const res = await request('POST', '/auth/login', {
      body: { email: 'rajesh@shreeenterprises.in', password: 'BillCraft@2026' },
    });
    assert.equal(res.status, 200);
    assert.ok(res.data.accessToken);
    assert.ok(res.data.refreshToken);
    assert.ok(res.data.organizations.length >= 2);
    accessToken = res.data.accessToken;
    refreshToken = res.data.refreshToken;
    primaryOrgId = res.data.organizations[0].id;
    secondaryOrgId = res.data.organizations[1].id;
  });

  await test('Auth rejects unauthenticated access and cross-org unauthorized membership', async () => {
    const unauth = await request('GET', '/templates');
    assert.equal(unauth.status, 401);

    const badOrg = await request('GET', '/templates', {
      token: accessToken,
      orgId: '00000000-0000-0000-0000-000000000000',
    });
    assert.equal(badOrg.status, 403);
  });

  await test('Refresh token rotation revokes old refresh token', async () => {
    const res = await request('POST', '/auth/refresh', {
      body: { refreshToken },
    });
    assert.equal(res.status, 200);
    assert.ok(res.data.accessToken);
    assert.ok(res.data.refreshToken);

    const replay = await request('POST', '/auth/refresh', {
      body: { refreshToken },
    });
    assert.equal(replay.status, 401);
    accessToken = res.data.accessToken;
    refreshToken = res.data.refreshToken;
  });

  await test('Template creation validates duplicate fieldId and increments version on save', async () => {
    const invalid = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Broken Duplicate Field',
        documentType: 'gst_invoice',
        formFields: [
          { fieldId: 'dup_key', type: 'text', label: 'A' },
          { fieldId: 'dup_key', type: 'text', label: 'B' },
        ],
        documentElements: [],
        bindings: [],
      },
    });
    assert.equal(invalid.status, 400);

    const createRes = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Custom API Test Template',
        description: 'Automated test template',
        documentType: 'gst_invoice',
        paperConfig: { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: [
          { fieldId: 'vehicle_no', type: 'text', label: 'Vehicle No', bindingKey: 'vehicle_no' },
        ],
        documentElements: [
          { id: 'el-h', type: 'business_name', x: 12, y: 12, width: 100, height: 10, content: '{{business_name}}', page: 1 },
          { id: 'el-v', type: 'text_block', x: 12, y: 24, width: 80, height: 8, content: 'Vehicle: {{vehicle_no}}', page: 1 },
          { id: 'el-t', type: 'product_table', x: 12, y: 40, width: 186, height: 80, page: 1 },
          { id: 'el-g', type: 'grand_total', x: 130, y: 130, width: 68, height: 12, content: 'Grand Total: {{grand_total}}', page: 1 },
        ],
        bindings: [{ fieldId: 'vehicle_no', variable: 'vehicle_no' }],
        styling: { primaryColor: '#2563EB' },
      },
    });
    assert.equal(createRes.status, 201);
    assert.equal(createRes.data.currentVersion, 1);
    createdTemplateId = createRes.data.id;

    const updateRes = await request('PUT', `/templates/${createdTemplateId}`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        ...createRes.data,
        name: 'Custom API Test Template v2',
      },
    });
    assert.equal(updateRes.status, 200);
    assert.equal(updateRes.data.currentVersion, 2);

    const versionsRes = await request('GET', `/templates/${createdTemplateId}/versions`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(versionsRes.status, 200);
    assert.equal(versionsRes.data.items.length, 2);

    const dupRes = await request('POST', `/templates/${createdTemplateId}/duplicate`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(dupRes.status, 201);
    assert.ok(dupRes.data.name.includes('(Copy)'));
  });

  await test('Multi-tenant isolation separates templates and customers across organizations', async () => {
    const primaryCusts = await request('GET', '/customers', { token: accessToken, orgId: primaryOrgId });
    const secondaryCusts = await request('GET', '/customers', { token: accessToken, orgId: secondaryOrgId });
    const primaryTpls = await request('GET', '/templates', { token: accessToken, orgId: primaryOrgId });
    const secondaryTpls = await request('GET', '/templates', { token: accessToken, orgId: secondaryOrgId });

    assert.ok(primaryCusts.data.items.length >= 4);
    assert.equal(secondaryCusts.data.items.length, 0);
    assert.ok(primaryTpls.data.items.length >= 6);
    assert.equal(secondaryTpls.data.items.length, 1);
  });

  await test('Customer and Product CRUD operate with organization scoping', async () => {
    const custRes = await request('POST', '/customers', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerName: 'Narmada Traders',
        businessName: 'Narmada Traders LLP',
        phone: '9825011223',
        email: 'billing@narmadatraders.in',
        gstin: '27AAACN1234F1Z2',
        billingAddress: 'Andheri East, Mumbai',
        state: 'Maharashtra',
        pincode: '400069',
      },
    });
    assert.equal(custRes.status, 201);
    createdCustomerId = custRes.data.id;

    const prodRes = await request('POST', '/products', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        productName: 'Ergonomic Desk Lamp',
        productCode: 'BC-LAMP-99',
        hsnSac: '9405',
        unit: 'Nos',
        price: 1500,
        gstRate: 18,
        category: 'Lighting',
        taxInclusive: false,
      },
    });
    assert.equal(prodRes.status, 201);
    createdProductId = prodRes.data.id;
  });

  await test('GST engine computes intra-state CGST+SGST, inter-state IGST, and tax-inclusive pricing', async () => {
    // Intra-state (Gujarat -> Gujarat): 2 x 4500 = 9000 + 18% = 10620 (CGST 810, SGST 810)
    const intra = await request('POST', '/tax/calculate', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        isGst: true,
        placeOfSupply: 'Gujarat',
        items: [{ name: 'Office Chair', quantity: 2, unitPrice: 4500, gstRate: 18, discountPercent: 0 }],
      },
    });
    assert.equal(intra.status, 200);
    assert.equal(intra.data.supplyType, 'intra_state');
    assert.equal(intra.data.cgstTotal, 810);
    assert.equal(intra.data.sgstTotal, 810);
    assert.equal(intra.data.igstTotal, 0);
    assert.equal(intra.data.grandTotal, 10620);

    // Inter-state (Gujarat -> Maharashtra): IGST 1620
    const inter = await request('POST', '/tax/calculate', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        isGst: true,
        placeOfSupply: 'Maharashtra',
        items: [{ name: 'Office Chair', quantity: 2, unitPrice: 4500, gstRate: 18, discountPercent: 0 }],
      },
    });
    assert.equal(inter.status, 200);
    assert.equal(inter.data.supplyType, 'inter_state');
    assert.equal(inter.data.cgstTotal, 0);
    assert.equal(inter.data.sgstTotal, 0);
    assert.equal(inter.data.igstTotal, 1620);
    assert.equal(inter.data.grandTotal, 10620);

    // Tax-inclusive reverse calculation: 1180 total at 18% -> taxable 1000, tax 180
    const inclusive = await request('POST', '/tax/calculate', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        isGst: true,
        placeOfSupply: 'Gujarat',
        items: [{ name: 'Inclusive Item', quantity: 1, unitPrice: 1180, gstRate: 18, taxInclusive: true }],
      },
    });
    assert.equal(inclusive.status, 200);
    assert.equal(inclusive.data.taxableTotal, 1000);
    assert.equal(inclusive.data.totalTax, 180);
    assert.equal(inclusive.data.grandTotal, 1180);
  });

  await test('Invoice creation, sequential numbering, immutability, and payment recording work end-to-end', async () => {
    const invRes = await request('POST', '/invoices', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: createdTemplateId,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        issueImmediately: true,
        customFields: { vehicle_no: 'GJ-05-AB-9090' },
        items: [
          {
            productId: createdProductId,
            name: 'Ergonomic Desk Lamp',
            hsnSac: '9405',
            unit: 'Nos',
            quantity: 2,
            unitPrice: 1500,
            gstRate: 18,
          },
        ],
      },
    });
    assert.equal(invRes.status, 201);
    assert.equal(invRes.data.status, 'Issued');
    assert.match(invRes.data.invoiceNumber, /^INV-2026-\d{4}$/);
    assert.equal(invRes.data.grandTotal, 3540);
    createdInvoiceId = invRes.data.id;

    // Immutability check: editing issued invoice returns 409
    const editRes = await request('PUT', `/invoices/${createdInvoiceId}`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { notes: 'Illegal tamper' },
    });
    assert.equal(editRes.status, 409);

    // Partial then full payment
    const pay1 = await request('POST', `/invoices/${createdInvoiceId}/payments`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { amount: 1540 },
    });
    assert.equal(pay1.status, 200);
    assert.equal(pay1.data.status, 'Partially Paid');

    const pay2 = await request('POST', `/invoices/${createdInvoiceId}/payments`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { amount: 2000 },
    });
    assert.equal(pay2.status, 200);
    assert.equal(pay2.data.status, 'Paid');
  });

  await test('Quotation workflow and one-click conversion to Invoice preserve quotation record', async () => {
    const qRes = await request('POST', '/quotations', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: createdTemplateId,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        status: 'Draft',
        items: [{ name: 'Bulk LED Monitor', hsnSac: '8528', unit: 'Nos', quantity: 1, unitPrice: 9500, gstRate: 18 }],
      },
    });
    assert.equal(qRes.status, 201);
    assert.match(qRes.data.quotationNumber, /^QUO-2026-\d{4}$/);
    createdQuotationId = qRes.data.id;

    // Cannot convert before Accepted
    const earlyConvert = await request('POST', `/quotations/${createdQuotationId}/convert`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(earlyConvert.status, 409);

    // Mark Accepted
    const acceptRes = await request('POST', `/quotations/${createdQuotationId}/issue`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { status: 'Accepted' },
    });
    assert.equal(acceptRes.status, 200);
    assert.equal(acceptRes.data.status, 'Accepted');

    // Convert
    const convRes = await request('POST', `/quotations/${createdQuotationId}/convert`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(convRes.status, 201);
    assert.match(convRes.data.invoiceNumber, /^INV-2026-\d{4}$/);
    assert.equal(convRes.data.sourceQuotationId, createdQuotationId);

    // Duplicate conversion prevented
    const dupConv = await request('POST', `/quotations/${createdQuotationId}/convert`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(dupConv.status, 409);
  });

  await test('Server-side PDF generation produces valid PDF binary and WhatsApp share metadata', async () => {
    const genRes = await request('POST', `/documents/${createdInvoiceId}/generate`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { kind: 'invoice' },
    });
    assert.equal(genRes.status, 201);
    assert.ok(genRes.data.sizeBytes > 1000);
    assert.ok(genRes.data.fileName.endsWith('.pdf'));

    const dlRes = await request('GET', `/documents/${createdInvoiceId}/download?kind=invoice`, {
      token: accessToken,
      orgId: primaryOrgId,
    });
    assert.equal(dlRes.status, 200);
    assert.ok(dlRes.headers.get('content-type').includes('application/pdf'));
    assert.equal(dlRes.data.subarray(0, 5).toString('utf8'), '%PDF-');

    const shareRes = await request('POST', `/documents/${createdInvoiceId}/share`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { kind: 'invoice' },
    });
    assert.equal(shareRes.status, 200);
    assert.ok(shareRes.data.whatsappUrl.startsWith('https://wa.me/919825011223?text='));
    assert.ok(shareRes.data.note.includes('Attach the downloaded PDF manually'));
  });

  await test('Dashboard, Reports, History, and Global Search return coherent records', async () => {
    const dash = await request('GET', '/reports/dashboard', { token: accessToken, orgId: primaryOrgId });
    assert.equal(dash.status, 200);
    assert.ok(dash.data.stats.totalInvoices >= 7);
    assert.ok(dash.data.stats.totalRevenue > 0);

    const reports = await request('GET', '/reports/analytics', { token: accessToken, orgId: primaryOrgId });
    assert.equal(reports.status, 200);
    assert.ok(reports.data.topCustomers.length >= 1);

    const search = await request('GET', '/search?q=Narmada', { token: accessToken, orgId: primaryOrgId });
    assert.equal(search.status, 200);
    assert.ok(Array.isArray(search.data.results));
    assert.ok(search.data.results.some((r) => r.type === 'customer' && r.title.includes('Narmada')));
  });

  await test('Storage abstraction uses LOCAL_STORAGE_DIR exclusively when STORAGE_DRIVER=local and only validates/initializes S3 when STORAGE_DRIVER=s3', async () => {
    const { createStorageDriver, LocalStorageDriver, S3CompatibleStorageDriver } = await import('../server/storage.js');

    const localEnv = {
      STORAGE_DRIVER: 'local',
      LOCAL_STORAGE_DIR: testStorageDir,
      get S3_BUCKET() { throw new Error('Should not access S3_BUCKET in local mode'); },
      get S3_REGION() { throw new Error('Should not access S3_REGION in local mode'); },
      get S3_ENDPOINT_URL() { throw new Error('Should not access S3_ENDPOINT_URL in local mode'); },
      get S3_ACCESS_KEY_ID() { throw new Error('Should not access S3_ACCESS_KEY_ID in local mode'); },
      get S3_SECRET_ACCESS_KEY() { throw new Error('Should not access S3_SECRET_ACCESS_KEY in local mode'); },
    };

    const localDriver = createStorageDriver(localEnv);
    assert.ok(localDriver instanceof LocalStorageDriver);
    assert.equal(localDriver.driverName, 'local');

    const sampleKey = 'documents/storage-check/test-file.pdf';
    await localDriver.saveFile(sampleKey, Buffer.from('%PDF-1.4 sample'), 'application/pdf');
    assert.equal(await localDriver.exists(sampleKey), true);
    assert.equal((await localDriver.readFile(sampleKey)).toString('utf8'), '%PDF-1.4 sample');
    assert.equal(fs.existsSync(path.join(testStorageDir, sampleKey)), true);

    await assert.rejects(() => localDriver.readFile('../outside.pdf'), /Invalid storage key path/);

    assert.throws(
      () => createStorageDriver({ STORAGE_DRIVER: 's3', S3_BUCKET: '' }),
      /S3_BUCKET is required/
    );

    assert.throws(
      () => createStorageDriver({ STORAGE_DRIVER: 's3', S3_BUCKET: 'billcraft-r2-bucket' }),
      /S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required/
    );

    const r2Driver = createStorageDriver({
      STORAGE_DRIVER: 's3',
      S3_BUCKET: 'billcraft-r2-bucket',
      S3_REGION: 'auto',
      S3_ENDPOINT_URL: 'https://demo-account.r2.cloudflarestorage.com',
      S3_ACCESS_KEY_ID: 'test-r2-key',
      S3_SECRET_ACCESS_KEY: 'test-r2-secret',
    });
    assert.ok(r2Driver instanceof S3CompatibleStorageDriver);
    assert.equal(r2Driver.driverName, 's3');
    assert.equal(r2Driver.bucket, 'billcraft-r2-bucket');
    assert.equal(r2Driver.endpointUrl, 'https://demo-account.r2.cloudflarestorage.com');
  });

  await test('Create Invoice workflow supports 0-field Step 2 auto-skip and 3 distinct custom-field templates with dynamic bindings, draft updates, and PDF generation', async () => {
    const schemaMod = await import('../shared/templateSchema.js');
    const {
      hasCustomFormFields,
      buildFormDefaultValues,
      resolveBoundCustomValues,
      resolveTextBindings,
      evaluateVisibilityRule,
    } = schemaMod;

    // Template 0: Zero interactive custom fields (only layout divider -> Step 2 auto-skip)
    const zeroFieldRes = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Minimal Fast GST (No Custom Fields)',
        documentType: 'gst_invoice',
        paperConfig: { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: [
          { id: 'ff_layout_only', fieldId: 'header_div', type: 'divider', label: 'Divider', visible: true },
        ],
        documentElements: [
          { id: 'z-h', type: 'business_name', x: 12, y: 12, width: 100, height: 10, content: '{{business_name}}', page: 1 },
          { id: 'z-t', type: 'product_table', x: 12, y: 30, width: 186, height: 80, page: 1 },
          { id: 'z-g', type: 'grand_total', x: 130, y: 120, width: 68, height: 12, content: 'Total: {{grand_total}}', page: 1 },
        ],
        bindings: [],
      },
    });
    assert.equal(zeroFieldRes.status, 201);
    const zeroTpl = (await request('GET', `/templates/${zeroFieldRes.data.id}`, { token: accessToken, orgId: primaryOrgId })).data;
    assert.equal(hasCustomFormFields(zeroTpl.formFields), false);

    const zeroInv = await request('POST', '/invoices', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: zeroTpl.id,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        issueImmediately: true,
        customFields: {},
        items: [{ productId: createdProductId, name: 'Ergonomic Desk Lamp', hsnSac: '9405', unit: 'Nos', quantity: 1, unitPrice: 1500, gstRate: 18 }],
      },
    });
    assert.equal(zeroInv.status, 201);
    assert.equal(zeroInv.data.status, 'Issued');

    // Template 1: Logistics & PO Dispatch Template (po_number, payment_mode, dispatch_mode, conditional dispatch_instructions)
    const tpl1Create = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Logistics Dispatch GST Invoice',
        documentType: 'gst_invoice',
        paperConfig: { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: [
          { id: 'l1', fieldId: 'po_number', type: 'text', label: 'PO Number', required: true, defaultValue: '' },
          { id: 'l2', fieldId: 'payment_mode', type: 'dropdown', label: 'Payment Mode', required: true, defaultValue: 'UPI / QR', options: ['UPI / QR', 'NEFT / Bank Transfer', 'Cheque'] },
          { id: 'l3', fieldId: 'dispatch_mode', type: 'radio_group', label: 'Dispatch Mode', defaultValue: 'Courier', options: ['Courier', 'Transport', 'Pickup'] },
          {
            id: 'l4',
            fieldId: 'dispatch_instructions',
            type: 'textarea',
            label: 'Dispatch Instructions',
            defaultValue: 'Handle with care',
            visibilityRule: { fieldId: 'dispatch_mode', operator: 'not_equals', value: 'Pickup' },
          },
        ],
        documentElements: [
          { id: 'l-h', type: 'business_name', x: 12, y: 12, width: 100, height: 10, content: '{{business_name}}', page: 1 },
          { id: 'l-po', type: 'text_block', x: 12, y: 24, width: 186, height: 12, content: 'PO: {{po_number}} | Mode: {{payment_mode}} | Ref: {{reference_number}}', page: 1 },
          { id: 'l-inst', type: 'text_block', x: 12, y: 36, width: 186, height: 10, content: 'Dispatch: {{dispatch_instructions}}', page: 1 },
          { id: 'l-tbl', type: 'product_table', x: 12, y: 50, width: 186, height: 80, page: 1 },
          { id: 'l-tot', type: 'grand_total', x: 130, y: 140, width: 68, height: 12, content: 'Total: {{grand_total}}', page: 1 },
        ],
        bindings: [{ formFieldId: 'po_number', documentVariable: 'reference_number' }],
      },
    });
    assert.equal(tpl1Create.status, 201);
    const tpl1 = (await request('GET', `/templates/${tpl1Create.data.id}`, { token: accessToken, orgId: primaryOrgId })).data;
    assert.equal(hasCustomFormFields(tpl1.formFields), true);
    assert.equal(evaluateVisibilityRule(tpl1.formFields[3].visibilityRule, { dispatch_mode: 'Pickup' }), false);
    assert.equal(evaluateVisibilityRule(tpl1.formFields[3].visibilityRule, { dispatch_mode: 'Courier' }), true);

    const defaults1 = buildFormDefaultValues(tpl1.formFields);
    assert.equal(defaults1.payment_mode, 'UPI / QR');
    assert.equal(defaults1.dispatch_instructions, 'Handle with care');

    // Save as Draft first, verify bound variables, then update Draft via PUT /invoices/:id, generate PDF, and issue
    const draft1 = await request('POST', '/invoices', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: tpl1.id,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        issueImmediately: false,
        customFields: {
          po_number: 'PO-2026-771',
          payment_mode: 'UPI / QR',
          dispatch_mode: 'Courier',
          dispatch_instructions: 'Deliver to Gate #4 before 5 PM',
        },
        items: [{ productId: createdProductId, name: 'Ergonomic Desk Lamp', hsnSac: '9405', unit: 'Nos', quantity: 2, unitPrice: 1500, gstRate: 18 }],
      },
    });
    assert.equal(draft1.status, 201);
    assert.equal(draft1.data.status, 'Draft');
    assert.equal(draft1.data.snapshot.customFields.po_number, 'PO-2026-771');
    assert.equal(draft1.data.snapshot.customFields.reference_number, 'PO-2026-771');
    assert.equal(draft1.data.snapshot.customFields.payment_mode, 'UPI / QR');
    assert.equal(draft1.data.snapshot.customFields.dispatch_instructions, 'Deliver to Gate #4 before 5 PM');

    const updatedDraft1 = await request('PUT', `/invoices/${draft1.data.id}`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: tpl1.id,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        issueImmediately: false,
        customFields: {
          po_number: 'PO-2026-771-REV',
          payment_mode: 'NEFT / Bank Transfer',
          dispatch_mode: 'Transport',
          dispatch_instructions: 'Unload at Warehouse B',
        },
        items: [{ productId: createdProductId, name: 'Ergonomic Desk Lamp', hsnSac: '9405', unit: 'Nos', quantity: 3, unitPrice: 1500, gstRate: 18 }],
      },
    });
    assert.equal(updatedDraft1.status, 200);
    assert.equal(updatedDraft1.data.status, 'Draft');
    assert.equal(updatedDraft1.data.grandTotal, 5310);
    assert.equal(updatedDraft1.data.snapshot.customFields.po_number, 'PO-2026-771-REV');
    assert.equal(updatedDraft1.data.snapshot.customFields.reference_number, 'PO-2026-771-REV');
    assert.equal(updatedDraft1.data.snapshot.customFields.payment_mode, 'NEFT / Bank Transfer');
    assert.equal(updatedDraft1.data.snapshot.customFields.dispatch_instructions, 'Unload at Warehouse B');

    const pdf1 = await request('GET', `/documents/${draft1.data.id}/download?kind=invoice`, { token: accessToken, orgId: primaryOrgId });
    assert.equal(pdf1.status, 200);
    assert.equal(pdf1.data.subarray(0, 5).toString('utf8'), '%PDF-');

    const issuedDraft1 = await request('PUT', `/invoices/${draft1.data.id}`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { issueImmediately: true },
    });
    assert.equal(issuedDraft1.status, 200);
    assert.equal(issuedDraft1.data.status, 'Issued');
    assert.match(issuedDraft1.data.invoiceNumber, /^INV-2026-\d{4}$/);

    // Issued invoice remains immutable
    const blockedUpdate = await request('PUT', `/invoices/${draft1.data.id}`, {
      token: accessToken,
      orgId: primaryOrgId,
      body: { notes: 'Should fail' },
    });
    assert.equal(blockedUpdate.status, 409);

    // Template 2: Agency Service Retainer Template (date, checkbox, conditional number, calculated formula, bindingKey)
    const tpl2Create = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Agency Retainer & Surcharge Invoice',
        documentType: 'service_invoice',
        paperConfig: { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: [
          { id: 's1', fieldId: 'project_code', type: 'text', label: 'Project Code', bindingKey: 'project_ref', required: true },
          { id: 's2', fieldId: 'billing_cycle', type: 'date', label: 'Billing Cycle Date', required: true },
          { id: 's3', fieldId: 'rush_delivery', type: 'checkbox', label: 'Rush SLA', checkboxLabel: 'Enable 24h SLA', checkedValue: 'Priority 24h' },
          {
            id: 's4',
            fieldId: 'rush_fee',
            type: 'number',
            label: 'Rush Fee',
            defaultValue: 0,
            visibilityRule: { fieldId: 'rush_delivery', operator: 'checked', value: '' },
          },
          { id: 's5', fieldId: 'extra_service_total', type: 'calculated', label: 'Extra Fee Total', formula: 'rush_fee + 250' },
        ],
        documentElements: [
          { id: 's-h', type: 'business_name', x: 12, y: 12, width: 100, height: 10, content: '{{business_name}}', page: 1 },
          { id: 's-meta', type: 'text_block', x: 12, y: 24, width: 186, height: 16, content: 'Project: {{project_code}} ({{project_ref}}) | Cycle: {{billing_cycle}} | SLA: {{rush_delivery}} | Extra: {{extra_service_total}}', page: 1 },
          { id: 's-tbl', type: 'product_table', x: 12, y: 45, width: 186, height: 80, page: 1 },
          { id: 's-tot', type: 'grand_total', x: 130, y: 135, width: 68, height: 12, content: 'Total: {{grand_total}}', page: 1 },
        ],
        bindings: [],
      },
    });
    assert.equal(tpl2Create.status, 201);
    const tpl2 = (await request('GET', `/templates/${tpl2Create.data.id}`, { token: accessToken, orgId: primaryOrgId })).data;
    assert.equal(hasCustomFormFields(tpl2.formFields), true);

    const inv2 = await request('POST', '/invoices', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: tpl2.id,
        placeOfSupply: 'Gujarat',
        isGst: true,
        issueImmediately: true,
        customFields: {
          project_code: 'CLOUD-2026-Q4',
          billing_cycle: '2026-11-01',
          rush_delivery: true,
          rush_fee: 500,
        },
        items: [{ name: 'Cloud Architecture Retainer', hsnSac: '998314', unit: 'Month', quantity: 1, unitPrice: 25000, gstRate: 18 }],
      },
    });
    assert.equal(inv2.status, 201);
    assert.equal(inv2.data.snapshot.customFields.project_code, 'CLOUD-2026-Q4');
    assert.equal(inv2.data.snapshot.customFields.project_ref, 'CLOUD-2026-Q4');
    assert.equal(inv2.data.snapshot.customFields.rush_delivery, 'Priority 24h');
    assert.equal(inv2.data.snapshot.customFields.extra_service_total, 750);

    const rendered2 = resolveTextBindings(tpl2.documentElements[1].content, inv2.data.snapshot.customFields);
    assert.equal(rendered2, 'Project: CLOUD-2026-Q4 (CLOUD-2026-Q4) | Cycle: 2026-11-01 | SLA: Priority 24h | Extra: 750');

    const pdf2 = await request('GET', `/documents/${inv2.data.id}/download?kind=invoice`, { token: accessToken, orgId: primaryOrgId });
    assert.equal(pdf2.status, 200);
    assert.equal(pdf2.data.subarray(0, 5).toString('utf8'), '%PDF-');

    // Template 3: Wholesale Freight & E-Way Bill Template (switch, number, explicit binding)
    const tpl3Create = await request('POST', '/templates', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        name: 'Wholesale Freight E-Way Bill Invoice',
        documentType: 'gst_invoice',
        paperConfig: { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: [
          { id: 'w1', fieldId: 'eway_bill_no', type: 'text', label: 'E-Way Bill No', required: true },
          { id: 'w2', fieldId: 'transporter_name', type: 'text', label: 'Transporter', required: true },
          { id: 'w3', fieldId: 'packages_count', type: 'number', label: 'Packages', defaultValue: 1 },
          { id: 'w4', fieldId: 'insured_transit', type: 'switch', label: 'Transit Insurance', checkedValue: 'Insured Transit' },
        ],
        documentElements: [
          { id: 'w-h', type: 'business_name', x: 12, y: 12, width: 100, height: 10, content: '{{business_name}}', page: 1 },
          { id: 'w-meta', type: 'text_block', x: 12, y: 24, width: 186, height: 14, content: 'EWB: {{eway_bill_no}} | Carrier: {{carrier_label}} | Pkgs: {{packages_count}} | {{insured_transit}}', page: 1 },
          { id: 'w-tbl', type: 'product_table', x: 12, y: 42, width: 186, height: 80, page: 1 },
          { id: 'w-tot', type: 'grand_total', x: 130, y: 130, width: 68, height: 12, content: 'Total: {{grand_total}}', page: 1 },
        ],
        bindings: [{ formFieldId: 'transporter_name', documentVariable: 'carrier_label' }],
      },
    });
    assert.equal(tpl3Create.status, 201);
    const tpl3 = (await request('GET', `/templates/${tpl3Create.data.id}`, { token: accessToken, orgId: primaryOrgId })).data;
    assert.equal(hasCustomFormFields(tpl3.formFields), true);

    const inv3 = await request('POST', '/invoices', {
      token: accessToken,
      orgId: primaryOrgId,
      body: {
        customerId: createdCustomerId,
        templateId: tpl3.id,
        placeOfSupply: 'Maharashtra',
        isGst: true,
        issueImmediately: true,
        customFields: {
          eway_bill_no: 'EWB-141098223344',
          transporter_name: 'VRL Logistics Ltd',
          packages_count: 14,
          insured_transit: true,
        },
        items: [{ productId: createdProductId, name: 'Ergonomic Desk Lamp', hsnSac: '9405', unit: 'Nos', quantity: 10, unitPrice: 1500, gstRate: 18 }],
      },
    });
    assert.equal(inv3.status, 201);
    const resolved3 = resolveBoundCustomValues({
      formFields: tpl3.formFields,
      bindings: tpl3.bindings,
      values: inv3.data.customFields,
    });
    assert.equal(resolved3.carrier_label, 'VRL Logistics Ltd');
    assert.equal(resolved3.insured_transit, 'Insured Transit');
    assert.equal(
      resolveTextBindings(tpl3.documentElements[1].content, inv3.data.snapshot.customFields),
      'EWB: EWB-141098223344 | Carrier: VRL Logistics Ltd | Pkgs: 14 | Insured Transit'
    );

    const pdf3 = await request('GET', `/documents/${inv3.data.id}/download?kind=invoice`, { token: accessToken, orgId: primaryOrgId });
    assert.equal(pdf3.status, 200);
    assert.equal(pdf3.data.subarray(0, 5).toString('utf8'), '%PDF-');
  });

  console.log(`\nAll ${passed} BillCraft API integration tests passed!`);
} finally {
  server.close();
  db.close();
  if (fs.existsSync(testDbFile)) fs.unlinkSync(testDbFile);
  if (fs.existsSync(testStorageDir)) fs.rmSync(testStorageDir, { recursive: true, force: true });
}
