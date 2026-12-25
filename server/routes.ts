import { Router, Response } from 'express';
import bcrypt from 'bcryptjs';
import { db, newId, nowIso } from './db.js';
import {
  AuthedRequest,
  issueTokenPair,
  requireAuth,
  requireOrgMembership,
  revokeRefreshToken,
  verifyRefreshToken,
  writeAuditLog,
  OrgRole,
} from './auth.js';
import { calculateDocumentTaxes } from './taxEngine.js';
import { generateDocumentPdfBuffer } from './pdfGenerator.js';
import { createStorageDriver } from './storage.js';
import { resolveBoundCustomValues, validateTemplateSchema } from '../shared/templateSchema.js';
import { DEFAULT_TEMPLATES } from '../shared/defaultTemplates.js';

const storage = createStorageDriver();
const WRITE_ROLES: OrgRole[] = ['Owner', 'Admin', 'Staff'];
const ADMIN_ROLES: OrgRole[] = ['Owner', 'Admin'];

/**
 * Concurrency-safe transactional sequence generator (mirrors PostgreSQL SELECT ... FOR UPDATE).
 */
function allocateDocumentNumber(orgId: string, docKind: 'invoice' | 'quotation', prefixOverride?: string): string {
  const settings = db
    .prepare('SELECT invoice_prefix, quotation_prefix, fiscal_year_label FROM organization_settings WHERE organization_id = ?')
    .get(orgId) as any;

  const prefix = prefixOverride || (docKind === 'invoice' ? settings?.invoice_prefix || 'INV' : settings?.quotation_prefix || 'QUO');
  const fiscalYear = settings?.fiscal_year_label || String(new Date().getFullYear());

  db.exec('BEGIN IMMEDIATE;');
  try {
    let seq = db
      .prepare('SELECT id, last_number FROM document_sequences WHERE organization_id = ? AND doc_kind = ? AND fiscal_year = ?')
      .get(orgId, docKind, fiscalYear) as any;

    let nextNum = 1;
    if (!seq) {
      db.prepare(
        'INSERT INTO document_sequences (id, organization_id, doc_kind, prefix, fiscal_year, last_number) VALUES (?, ?, ?, ?, ?, 1)'
      ).run(newId(), orgId, docKind, prefix, fiscalYear);
    } else {
      nextNum = Number(seq.last_number) + 1;
      db.prepare('UPDATE document_sequences SET last_number = ?, prefix = ? WHERE id = ?').run(nextNum, prefix, seq.id);
    }
    db.exec('COMMIT;');
    return `${prefix}-${fiscalYear}-${String(nextNum).padStart(4, '0')}`;
  } catch (err) {
    db.exec('ROLLBACK;');
    throw err;
  }
}

function hydrateTemplate(tplRow: any) {
  if (!tplRow) return null;
  const ver = db
    .prepare('SELECT * FROM template_versions WHERE template_id = ? AND version_number = ?')
    .get(tplRow.id, tplRow.current_version) as any;

  return {
    id: tplRow.id,
    organizationId: tplRow.organization_id,
    name: tplRow.name,
    description: tplRow.description,
    documentType: tplRow.document_type,
    paperSize: tplRow.paper_size,
    currentVersion: tplRow.current_version,
    currentVersionId: ver?.id || null,
    isArchived: Boolean(tplRow.is_archived),
    createdAt: tplRow.created_at,
    updatedAt: tplRow.updated_at,
    paperConfig: ver ? JSON.parse(ver.paper_config_json) : { size: tplRow.paper_size },
    formFields: ver ? JSON.parse(ver.form_fields_json) : [],
    documentElements: ver ? JSON.parse(ver.document_elements_json) : [],
    bindings: ver ? JSON.parse(ver.bindings_json) : [],
    styling: ver ? JSON.parse(ver.styling_json) : {},
  };
}

export function createApiV1Router() {
  const router = Router();

  // Healthcheck
  router.get('/health', (_req, res) => {
    res.json({ status: 'ok', service: 'billcraft-api', version: 'v1', storageDriver: storage.driverName });
  });

  router.get('/health/db', (_req, res) => {
    try {
      db.prepare('SELECT 1 AS ok').get();
      res.json({ status: 'ok', dialect: 'sqlite', detail: 'ok' });
    } catch (err: any) {
      res.status(503).json({ status: 'error', dialect: 'sqlite', detail: err?.message || 'Database check failed' });
    }
  });

  // ==========================
  // AUTHENTICATION
  // ==========================
  router.post('/auth/register', (req, res) => {
    const { email, password, fullName, organizationName } = req.body || {};
    if (!email || !password || !fullName) {
      return res.status(400).json({ detail: 'email, password, and fullName are required.' });
    }
    if (String(password).length < 6) {
      return res.status(400).json({ detail: 'Password must be at least 6 characters.' });
    }
    const existing = db.prepare('SELECT id FROM users WHERE LOWER(email) = LOWER(?)').get(email);
    if (existing) {
      return res.status(409).json({ detail: 'An account with this email already exists.' });
    }

    const ts = nowIso();
    const userId = newId();
    const orgId = newId();
    const orgName = String(organizationName || `${fullName}'s Business`).trim();
    const slug = `${orgName.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${orgId.slice(0, 6)}`;
    const passHash = bcrypt.hashSync(String(password), 10);

    db.exec('BEGIN IMMEDIATE;');
    try {
      db.prepare('INSERT INTO users (id, email, full_name, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)')
        .run(userId, String(email).toLowerCase().trim(), String(fullName).trim(), passHash, ts, ts);
      db.prepare('INSERT INTO organizations (id, name, slug, currency, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)')
        .run(orgId, orgName, slug, 'INR', ts, ts);
      db.prepare('INSERT INTO organization_users (id, organization_id, user_id, role, created_at) VALUES (?, ?, ?, ?, ?)')
        .run(newId(), orgId, userId, 'Owner', ts);
      db.prepare(`
        INSERT INTO business_profiles (id, organization_id, business_name, state, email, logo_url, default_terms, updated_at)
        VALUES (?, ?, ?, 'Gujarat', ?, '/src/assets/images/shree_enterprises_logo_1794545384963.jpg', 'Subject to local jurisdiction.', ?)
      `).run(newId(), orgId, orgName, String(email).toLowerCase().trim(), ts);
      db.prepare(`
        INSERT INTO organization_settings (id, organization_id, invoice_prefix, quotation_prefix, fiscal_year_label, default_gst_enabled, round_off_enabled, whatsapp_country_code, updated_at)
        VALUES (?, ?, 'INV', 'QUO', '2026', 1, 1, '91', ?)
      `).run(newId(), orgId, ts);

      // Seed default GST Invoice template for new organization
      const tpl = DEFAULT_TEMPLATES[0];
      const tplId = newId();
      db.prepare(`
        INSERT INTO templates (id, organization_id, name, description, document_type, paper_size, current_version, is_archived, created_by, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
      `).run(tplId, orgId, tpl.name, tpl.description, tpl.documentType, tpl.paperConfig.size, userId, ts, ts);
      db.prepare(`
        INSERT INTO template_versions (id, template_id, version_number, paper_config_json, form_fields_json, document_elements_json, bindings_json, styling_json, created_by, created_at)
        VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
      `).run(newId(), tplId, JSON.stringify(tpl.paperConfig), JSON.stringify(tpl.formFields), JSON.stringify(tpl.documentElements), JSON.stringify(tpl.bindings), JSON.stringify(tpl.styling), userId, ts);

      db.exec('COMMIT;');
    } catch (err) {
      db.exec('ROLLBACK;');
      throw err;
    }

    const tokens = issueTokenPair({ id: userId, email: String(email).toLowerCase(), fullName: String(fullName) });
    return res.status(201).json({
      ...tokens,
      user: { id: userId, email: String(email).toLowerCase(), fullName: String(fullName), avatarUrl: null },
      organizations: [{ id: orgId, name: orgName, slug, currency: 'INR', role: 'Owner' }],
    });
  });

  router.post('/auth/login', (req, res) => {
    const { email, password } = req.body || {};
    if (!email || !password) {
      return res.status(400).json({ detail: 'Email and password are required.' });
    }
    const user = db.prepare('SELECT * FROM users WHERE LOWER(email) = LOWER(?)').get(String(email).trim()) as any;
    if (!user || !bcrypt.compareSync(String(password), user.password_hash)) {
      return res.status(401).json({ detail: 'Invalid email or password.' });
    }
    const orgs = db
      .prepare(`
        SELECT o.id, o.name, o.slug, o.currency, ou.role
        FROM organizations o
        JOIN organization_users ou ON ou.organization_id = o.id
        WHERE ou.user_id = ?
        ORDER BY o.created_at ASC
      `)
      .all(user.id);

    const tokens = issueTokenPair({ id: user.id, email: user.email, fullName: user.full_name });
    return res.json({
      ...tokens,
      user: { id: user.id, email: user.email, fullName: user.full_name, avatarUrl: user.avatar_url },
      organizations: orgs,
    });
  });

  router.post('/auth/refresh', (req, res) => {
    const { refreshToken } = req.body || {};
    if (!refreshToken) {
      return res.status(400).json({ detail: 'refreshToken is required.' });
    }
    const verified = verifyRefreshToken(String(refreshToken));
    if (!verified) {
      return res.status(401).json({ detail: 'Refresh token is expired or revoked.' });
    }
    revokeRefreshToken(String(refreshToken));
    const user = db.prepare('SELECT id, email, full_name FROM users WHERE id = ?').get(verified.sub) as any;
    if (!user) return res.status(401).json({ detail: 'User not found.' });
    const tokens = issueTokenPair({ id: user.id, email: user.email, fullName: user.full_name });
    return res.json(tokens);
  });

  router.post('/auth/logout', (req, res) => {
    const { refreshToken } = req.body || {};
    if (refreshToken) revokeRefreshToken(String(refreshToken));
    return res.json({ success: true });
  });

  router.get('/auth/me', requireAuth, (req: AuthedRequest, res: Response) => {
    const user = db.prepare('SELECT id, email, full_name, avatar_url FROM users WHERE id = ?').get(req.user!.id) as any;
    const orgs = db
      .prepare(`
        SELECT o.id, o.name, o.slug, o.currency, ou.role
        FROM organizations o
        JOIN organization_users ou ON ou.organization_id = o.id
        WHERE ou.user_id = ?
        ORDER BY o.created_at ASC
      `)
      .all(req.user!.id);
    return res.json({
      user: { id: user.id, email: user.email, fullName: user.full_name, avatarUrl: user.avatar_url },
      organizations: orgs,
    });
  });

  // ==========================
  // ORGANIZATIONS & MEMBERS
  // ==========================
  router.get('/organizations', requireAuth, (req: AuthedRequest, res: Response) => {
    const rows = db
      .prepare(`
        SELECT o.id, o.name, o.slug, o.currency, o.created_at, ou.role
        FROM organizations o
        JOIN organization_users ou ON ou.organization_id = o.id
        WHERE ou.user_id = ?
        ORDER BY o.created_at ASC
      `)
      .all(req.user!.id);
    res.json({ items: rows });
  });

  router.post('/organizations', requireAuth, (req: AuthedRequest, res: Response) => {
    const { name, state = 'Gujarat', gstin = '' } = req.body || {};
    if (!name || String(name).trim().length < 2) {
      return res.status(400).json({ detail: 'Organization name is required.' });
    }
    const ts = nowIso();
    const orgId = newId();
    const cleanName = String(name).trim();
    const slug = `${cleanName.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${orgId.slice(0, 6)}`;

    db.prepare('INSERT INTO organizations (id, name, slug, currency, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)')
      .run(orgId, cleanName, slug, 'INR', ts, ts);
    db.prepare('INSERT INTO organization_users (id, organization_id, user_id, role, created_at) VALUES (?, ?, ?, ?, ?)')
      .run(newId(), orgId, req.user!.id, 'Owner', ts);
    db.prepare(`
      INSERT INTO business_profiles (id, organization_id, business_name, gstin, state, logo_url, default_terms, updated_at)
      VALUES (?, ?, ?, ?, ?, '/src/assets/images/shree_enterprises_logo_1794545384963.jpg', 'Subject to local jurisdiction.', ?)
    `).run(newId(), orgId, cleanName, String(gstin), String(state), ts);
    db.prepare(`
      INSERT INTO organization_settings (id, organization_id, invoice_prefix, quotation_prefix, fiscal_year_label, default_gst_enabled, round_off_enabled, whatsapp_country_code, updated_at)
      VALUES (?, ?, 'INV', 'QUO', '2026', 1, 1, '91', ?)
    `).run(newId(), orgId, ts);

    // Seed GST Invoice template
    const tpl = DEFAULT_TEMPLATES[0];
    const tplId = newId();
    db.prepare(`
      INSERT INTO templates (id, organization_id, name, description, document_type, paper_size, current_version, is_archived, created_by, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
    `).run(tplId, orgId, tpl.name, tpl.description, tpl.documentType, tpl.paperConfig.size, req.user!.id, ts, ts);
    db.prepare(`
      INSERT INTO template_versions (id, template_id, version_number, paper_config_json, form_fields_json, document_elements_json, bindings_json, styling_json, created_by, created_at)
      VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
    `).run(newId(), tplId, JSON.stringify(tpl.paperConfig), JSON.stringify(tpl.formFields), JSON.stringify(tpl.documentElements), JSON.stringify(tpl.bindings), JSON.stringify(tpl.styling), req.user!.id, ts);

    writeAuditLog(orgId, req.user!.id, 'organization.created', 'organization', orgId, { name: cleanName });
    res.status(201).json({ id: orgId, name: cleanName, slug, currency: 'INR', role: 'Owner' });
  });

  router.get('/organizations/:id/members', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    if (req.params.id !== req.orgId) {
      const check = db
        .prepare('SELECT role FROM organization_users WHERE organization_id = ? AND user_id = ?')
        .get(req.params.id, req.user!.id);
      if (!check) return res.status(403).json({ detail: 'Forbidden: Not a member of this organization.' });
    }
    const members = db
      .prepare(`
        SELECT ou.id, ou.role, ou.created_at, u.id AS userId, u.email, u.full_name AS fullName, u.avatar_url AS avatarUrl
        FROM organization_users ou
        JOIN users u ON u.id = ou.user_id
        WHERE ou.organization_id = ?
        ORDER BY ou.created_at ASC
      `)
      .all(req.params.id);
    res.json({ items: members });
  });

  router.post('/organizations/:id/members', requireAuth, requireOrgMembership(ADMIN_ROLES), (req: AuthedRequest, res: Response) => {
    if (req.params.id !== req.orgId) {
      return res.status(403).json({ detail: 'Organization mismatch.' });
    }
    const { email, fullName, role = 'Staff', password = 'Member@2026' } = req.body || {};
    if (!email || !['Owner', 'Admin', 'Staff', 'Viewer'].includes(role)) {
      return res.status(400).json({ detail: 'Valid email and role (Owner, Admin, Staff, Viewer) required.' });
    }
    const ts = nowIso();
    let user = db.prepare('SELECT id, email, full_name FROM users WHERE LOWER(email) = LOWER(?)').get(String(email).trim()) as any;
    if (!user) {
      const uid = newId();
      const nameVal = String(fullName || email.split('@')[0]).trim();
      db.prepare('INSERT INTO users (id, email, full_name, password_hash, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, ?)')
        .run(uid, String(email).toLowerCase().trim(), nameVal, bcrypt.hashSync(String(password), 10), ts, ts);
      user = { id: uid, email: String(email).toLowerCase().trim(), full_name: nameVal };
    }
    const existingMember = db
      .prepare('SELECT id FROM organization_users WHERE organization_id = ? AND user_id = ?')
      .get(req.orgId!, user.id);
    if (existingMember) {
      return res.status(409).json({ detail: 'User is already a member of this organization.' });
    }
    const membershipId = newId();
    db.prepare('INSERT INTO organization_users (id, organization_id, user_id, role, created_at) VALUES (?, ?, ?, ?, ?)')
      .run(membershipId, req.orgId!, user.id, role, ts);
    writeAuditLog(req.orgId!, req.user!.id, 'member.invited', 'organization_user', membershipId, { email: user.email, role });
    res.status(201).json({ id: membershipId, userId: user.id, email: user.email, fullName: user.full_name, role });
  });

  router.put('/organizations/:id/members/:memberId', requireAuth, requireOrgMembership(ADMIN_ROLES), (req: AuthedRequest, res: Response) => {
    const { role } = req.body || {};
    if (!['Owner', 'Admin', 'Staff', 'Viewer'].includes(role)) {
      return res.status(400).json({ detail: 'Invalid role.' });
    }
    const existing = db
      .prepare('SELECT * FROM organization_users WHERE id = ? AND organization_id = ?')
      .get(req.params.memberId, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Member not found.' });
    db.prepare('UPDATE organization_users SET role = ? WHERE id = ?').run(role, existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'member.role_updated', 'organization_user', existing.id, { role });
    res.json({ id: existing.id, role });
  });

  router.get('/organizations/:id/settings', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const profile = db.prepare('SELECT * FROM business_profiles WHERE organization_id = ?').get(req.orgId!) as any;
    const settings = db.prepare('SELECT * FROM organization_settings WHERE organization_id = ?').get(req.orgId!) as any;
    const auditLogs = db
      .prepare(`
        SELECT al.id, al.action, al.entity_type AS entityType, al.entity_id AS entityId, al.metadata_json AS metadataJson, al.created_at AS createdAt,
               u.full_name AS userName
        FROM audit_logs al
        LEFT JOIN users u ON u.id = al.user_id
        WHERE al.organization_id = ?
        ORDER BY al.created_at DESC
        LIMIT 30
      `)
      .all(req.orgId!);

    res.json({
      businessProfile: profile
        ? {
            businessName: profile.business_name,
            gstin: profile.gstin,
            pan: profile.pan,
            phone: profile.phone,
            email: profile.email,
            website: profile.website,
            address: profile.address,
            city: profile.city,
            state: profile.state,
            pincode: profile.pincode,
            logoUrl: profile.logo_url,
            upiId: profile.upi_id,
            bankDetails: profile.bank_details,
            defaultTerms: profile.default_terms,
          }
        : null,
      settings: settings
        ? {
            invoicePrefix: settings.invoice_prefix,
            quotationPrefix: settings.quotation_prefix,
            fiscalYearLabel: settings.fiscal_year_label,
            defaultGstEnabled: Boolean(settings.default_gst_enabled),
            roundOffEnabled: Boolean(settings.round_off_enabled),
            whatsappCountryCode: settings.whatsapp_country_code,
          }
        : null,
      auditLogs: auditLogs.map((a: any) => ({ ...a, metadata: JSON.parse(a.metadataJson || '{}') })),
    });
  });

  router.put('/organizations/:id/settings', requireAuth, requireOrgMembership(ADMIN_ROLES), (req: AuthedRequest, res: Response) => {
    const { businessProfile, settings } = req.body || {};
    const ts = nowIso();
    if (businessProfile) {
      db.prepare(`
        UPDATE business_profiles
        SET business_name = COALESCE(?, business_name),
            gstin = COALESCE(?, gstin),
            pan = COALESCE(?, pan),
            phone = COALESCE(?, phone),
            email = COALESCE(?, email),
            website = COALESCE(?, website),
            address = COALESCE(?, address),
            city = COALESCE(?, city),
            state = COALESCE(?, state),
            pincode = COALESCE(?, pincode),
            logo_url = COALESCE(?, logo_url),
            upi_id = COALESCE(?, upi_id),
            bank_details = COALESCE(?, bank_details),
            default_terms = COALESCE(?, default_terms),
            updated_at = ?
        WHERE organization_id = ?
      `).run(
        businessProfile.businessName ?? null,
        businessProfile.gstin ?? null,
        businessProfile.pan ?? null,
        businessProfile.phone ?? null,
        businessProfile.email ?? null,
        businessProfile.website ?? null,
        businessProfile.address ?? null,
        businessProfile.city ?? null,
        businessProfile.state ?? null,
        businessProfile.pincode ?? null,
        businessProfile.logoUrl ?? null,
        businessProfile.upiId ?? null,
        businessProfile.bankDetails ?? null,
        businessProfile.defaultTerms ?? null,
        ts,
        req.orgId!
      );
      db.prepare('UPDATE organizations SET name = COALESCE(?, name), updated_at = ? WHERE id = ?')
        .run(businessProfile.businessName ?? null, ts, req.orgId!);
    }
    if (settings) {
      db.prepare(`
        UPDATE organization_settings
        SET invoice_prefix = COALESCE(?, invoice_prefix),
            quotation_prefix = COALESCE(?, quotation_prefix),
            fiscal_year_label = COALESCE(?, fiscal_year_label),
            default_gst_enabled = COALESCE(?, default_gst_enabled),
            round_off_enabled = COALESCE(?, round_off_enabled),
            whatsapp_country_code = COALESCE(?, whatsapp_country_code),
            updated_at = ?
        WHERE organization_id = ?
      `).run(
        settings.invoicePrefix ?? null,
        settings.quotationPrefix ?? null,
        settings.fiscalYearLabel ?? null,
        settings.defaultGstEnabled === undefined ? null : settings.defaultGstEnabled ? 1 : 0,
        settings.roundOffEnabled === undefined ? null : settings.roundOffEnabled ? 1 : 0,
        settings.whatsappCountryCode ?? null,
        ts,
        req.orgId!
      );
    }
    writeAuditLog(req.orgId!, req.user!.id, 'organization.settings_updated', 'organization', req.orgId!, {});
    res.json({ success: true });
  });

  // ==========================
  // TEMPLATES & VERSIONING
  // ==========================
  router.get('/templates', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const search = String(req.query.search || '').trim().toLowerCase();
    const docType = String(req.query.documentType || '').trim();
    const includeArchived = req.query.includeArchived === 'true';

    let sql = 'SELECT * FROM templates WHERE organization_id = ?';
    const params: any[] = [req.orgId!];
    if (!includeArchived) sql += ' AND is_archived = 0';
    if (docType) {
      sql += ' AND document_type = ?';
      params.push(docType);
    }
    sql += ' ORDER BY updated_at DESC';

    let rows = db.prepare(sql).all(...params) as any[];
    if (search) {
      rows = rows.filter(
        (r) => r.name.toLowerCase().includes(search) || (r.description || '').toLowerCase().includes(search)
      );
    }
    res.json({ items: rows.map(hydrateTemplate) });
  });

  router.post('/templates', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const body = req.body || {};
    if (!body.name || !body.documentType) {
      return res.status(400).json({ detail: 'Template name and documentType are required.' });
    }
    const validation = validateTemplateSchema({
      formFields: body.formFields || [],
      documentElements: body.documentElements || [],
      bindings: body.bindings || [],
    });
    if (validation.errors.length > 0) {
      return res.status(400).json({ detail: validation.errors.join(' ') });
    }

    const ts = nowIso();
    const tplId = newId();
    const paperConfig = body.paperConfig || { size: body.paperSize || 'A4', widthMm: 210, heightMm: 297 };

    db.prepare(`
      INSERT INTO templates (
        id, organization_id, name, description, document_type, paper_size,
        current_version, is_archived, created_by, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
    `).run(
      tplId,
      req.orgId!,
      String(body.name).trim(),
      String(body.description || '').trim(),
      body.documentType,
      paperConfig.size || 'A4',
      req.user!.id,
      ts,
      ts
    );

    db.prepare(`
      INSERT INTO template_versions (
        id, template_id, version_number, paper_config_json, form_fields_json,
        document_elements_json, bindings_json, styling_json, created_by, created_at
      ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      newId(),
      tplId,
      JSON.stringify(paperConfig),
      JSON.stringify(body.formFields || []),
      JSON.stringify(body.documentElements || []),
      JSON.stringify(body.bindings || []),
      JSON.stringify(body.styling || {}),
      req.user!.id,
      ts
    );

    writeAuditLog(req.orgId!, req.user!.id, 'template.created', 'template', tplId, { name: body.name });
    const row = db.prepare('SELECT * FROM templates WHERE id = ?').get(tplId);
    res.status(201).json(hydrateTemplate(row));
  });

  router.get('/templates/:id', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const row = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!);
    if (!row) return res.status(404).json({ detail: 'Template not found.' });
    res.json(hydrateTemplate(row));
  });

  router.put('/templates/:id', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Template not found.' });

    const body = req.body || {};
    if (body.archive !== undefined) {
      db.prepare('UPDATE templates SET is_archived = ?, updated_at = ? WHERE id = ?').run(body.archive ? 1 : 0, nowIso(), existing.id);
      writeAuditLog(req.orgId!, req.user!.id, body.archive ? 'template.archived' : 'template.restored', 'template', existing.id, {});
      return res.json(hydrateTemplate(db.prepare('SELECT * FROM templates WHERE id = ?').get(existing.id)));
    }

    const validation = validateTemplateSchema({
      formFields: body.formFields || [],
      documentElements: body.documentElements || [],
      bindings: body.bindings || [],
    });
    if (validation.errors.length > 0) {
      return res.status(400).json({ detail: validation.errors.join(' ') });
    }

    const ts = nowIso();
    const nextVersion = Number(existing.current_version) + 1;
    const paperConfig = body.paperConfig || { size: existing.paper_size, widthMm: 210, heightMm: 297 };

    db.exec('BEGIN IMMEDIATE;');
    try {
      db.prepare(`
        UPDATE templates
        SET name = ?, description = ?, document_type = ?, paper_size = ?, current_version = ?, updated_at = ?
        WHERE id = ?
      `).run(
        String(body.name || existing.name).trim(),
        String(body.description ?? existing.description ?? ''),
        body.documentType || existing.document_type,
        paperConfig.size || existing.paper_size,
        nextVersion,
        ts,
        existing.id
      );

      db.prepare(`
        INSERT INTO template_versions (
          id, template_id, version_number, paper_config_json, form_fields_json,
          document_elements_json, bindings_json, styling_json, created_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        newId(),
        existing.id,
        nextVersion,
        JSON.stringify(paperConfig),
        JSON.stringify(body.formFields || []),
        JSON.stringify(body.documentElements || []),
        JSON.stringify(body.bindings || []),
        JSON.stringify(body.styling || {}),
        req.user!.id,
        ts
      );
      db.exec('COMMIT;');
    } catch (err) {
      db.exec('ROLLBACK;');
      throw err;
    }

    writeAuditLog(req.orgId!, req.user!.id, 'template.version_saved', 'template', existing.id, { version: nextVersion });
    res.json(hydrateTemplate(db.prepare('SELECT * FROM templates WHERE id = ?').get(existing.id)));
  });

  router.delete('/templates/:id', requireAuth, requireOrgMembership(ADMIN_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Template not found.' });
    const inUseInv = db.prepare('SELECT id FROM invoices WHERE template_id = ? LIMIT 1').get(existing.id);
    const inUseQuo = db.prepare('SELECT id FROM quotations WHERE template_id = ? LIMIT 1').get(existing.id);
    if (inUseInv || inUseQuo) {
      db.prepare('UPDATE templates SET is_archived = 1, updated_at = ? WHERE id = ?').run(nowIso(), existing.id);
      return res.json({ archived: true, detail: 'Template is linked to historical documents and was archived.' });
    }
    db.prepare('DELETE FROM templates WHERE id = ?').run(existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'template.deleted', 'template', existing.id, { name: existing.name });
    res.json({ deleted: true });
  });

  router.get('/templates/:id/versions', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const tpl = db.prepare('SELECT id FROM templates WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!);
    if (!tpl) return res.status(404).json({ detail: 'Template not found.' });
    const versions = db
      .prepare(`
        SELECT tv.*, u.full_name AS createdByName
        FROM template_versions tv
        LEFT JOIN users u ON u.id = tv.created_by
        WHERE tv.template_id = ?
        ORDER BY tv.version_number DESC
      `)
      .all(req.params.id);
    res.json({
      items: versions.map((v: any) => ({
        id: v.id,
        versionNumber: v.version_number,
        createdAt: v.created_at,
        createdByName: v.createdByName || 'System',
        paperConfig: JSON.parse(v.paper_config_json),
        formFields: JSON.parse(v.form_fields_json),
        documentElements: JSON.parse(v.document_elements_json),
        bindings: JSON.parse(v.bindings_json),
        styling: JSON.parse(v.styling_json),
      })),
    });
  });

  router.post('/templates/:id/duplicate', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!);
    if (!existing) return res.status(404).json({ detail: 'Template not found.' });
    const hydrated = hydrateTemplate(existing)!;
    const ts = nowIso();
    const copyId = newId();
    const copyName = `${hydrated.name} (Copy)`;

    db.prepare(`
      INSERT INTO templates (
        id, organization_id, name, description, document_type, paper_size,
        current_version, is_archived, created_by, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, 1, 0, ?, ?, ?)
    `).run(copyId, req.orgId!, copyName, hydrated.description, hydrated.documentType, hydrated.paperSize, req.user!.id, ts, ts);

    db.prepare(`
      INSERT INTO template_versions (
        id, template_id, version_number, paper_config_json, form_fields_json,
        document_elements_json, bindings_json, styling_json, created_by, created_at
      ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      newId(),
      copyId,
      JSON.stringify(hydrated.paperConfig),
      JSON.stringify(hydrated.formFields),
      JSON.stringify(hydrated.documentElements),
      JSON.stringify(hydrated.bindings),
      JSON.stringify(hydrated.styling),
      req.user!.id,
      ts
    );
    writeAuditLog(req.orgId!, req.user!.id, 'template.duplicated', 'template', copyId, { sourceId: hydrated.id });
    res.status(201).json(hydrateTemplate(db.prepare('SELECT * FROM templates WHERE id = ?').get(copyId)));
  });

  // ==========================
  // CUSTOMERS
  // ==========================
  router.get('/customers', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const search = String(req.query.search || '').trim().toLowerCase();
    const includeArchived = req.query.includeArchived === 'true';

    let sql = 'SELECT * FROM customers WHERE organization_id = ?';
    if (!includeArchived) sql += ' AND is_archived = 0';
    sql += ' ORDER BY created_at DESC';

    let rows = db.prepare(sql).all(req.orgId!) as any[];
    if (search) {
      rows = rows.filter(
        (c) =>
          c.customer_name.toLowerCase().includes(search) ||
          (c.business_name || '').toLowerCase().includes(search) ||
          (c.phone || '').toLowerCase().includes(search) ||
          (c.gstin || '').toLowerCase().includes(search)
      );
    }

    const items = rows.map((c) => ({
      id: c.id,
      organizationId: c.organization_id,
      customerName: c.customer_name,
      businessName: c.business_name,
      phone: c.phone,
      email: c.email,
      gstin: c.gstin,
      billingAddress: c.billing_address,
      shippingAddress: c.shipping_address,
      state: c.state,
      pincode: c.pincode,
      isArchived: Boolean(c.is_archived),
      createdAt: c.created_at,
      updatedAt: c.updated_at,
    }));
    res.json({ items });
  });

  router.post('/customers', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const b = req.body || {};
    if (!b.customerName || !b.phone) {
      return res.status(400).json({ detail: 'customerName and phone are required.' });
    }
    const ts = nowIso();
    const id = newId();
    db.prepare(`
      INSERT INTO customers (
        id, organization_id, customer_name, business_name, phone, email, gstin,
        billing_address, shipping_address, state, pincode, is_archived, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
    `).run(
      id,
      req.orgId!,
      String(b.customerName).trim(),
      String(b.businessName || b.customerName).trim(),
      String(b.phone).trim(),
      String(b.email || '').trim(),
      String(b.gstin || '').trim(),
      String(b.billingAddress || '').trim(),
      String(b.shippingAddress || b.billingAddress || '').trim(),
      String(b.state || 'Gujarat').trim(),
      String(b.pincode || '').trim(),
      ts,
      ts
    );
    writeAuditLog(req.orgId!, req.user!.id, 'customer.created', 'customer', id, { name: b.customerName });
    const row = db.prepare('SELECT * FROM customers WHERE id = ?').get(id) as any;
    res.status(201).json({
      id: row.id,
      customerName: row.customer_name,
      businessName: row.business_name,
      phone: row.phone,
      email: row.email,
      gstin: row.gstin,
      billingAddress: row.billing_address,
      shippingAddress: row.shipping_address,
      state: row.state,
      pincode: row.pincode,
      isArchived: Boolean(row.is_archived),
      createdAt: row.created_at,
    });
  });

  router.put('/customers/:id', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Customer not found.' });
    const b = req.body || {};
    const ts = nowIso();
    db.prepare(`
      UPDATE customers
      SET customer_name = COALESCE(?, customer_name),
          business_name = COALESCE(?, business_name),
          phone = COALESCE(?, phone),
          email = COALESCE(?, email),
          gstin = COALESCE(?, gstin),
          billing_address = COALESCE(?, billing_address),
          shipping_address = COALESCE(?, shipping_address),
          state = COALESCE(?, state),
          pincode = COALESCE(?, pincode),
          is_archived = COALESCE(?, is_archived),
          updated_at = ?
      WHERE id = ?
    `).run(
      b.customerName ?? null,
      b.businessName ?? null,
      b.phone ?? null,
      b.email ?? null,
      b.gstin ?? null,
      b.billingAddress ?? null,
      b.shippingAddress ?? null,
      b.state ?? null,
      b.pincode ?? null,
      b.isArchived === undefined ? null : b.isArchived ? 1 : 0,
      ts,
      existing.id
    );
    writeAuditLog(req.orgId!, req.user!.id, 'customer.updated', 'customer', existing.id, {});
    const row = db.prepare('SELECT * FROM customers WHERE id = ?').get(existing.id) as any;
    res.json({
      id: row.id,
      customerName: row.customer_name,
      businessName: row.business_name,
      phone: row.phone,
      email: row.email,
      gstin: row.gstin,
      billingAddress: row.billing_address,
      shippingAddress: row.shipping_address,
      state: row.state,
      pincode: row.pincode,
      isArchived: Boolean(row.is_archived),
    });
  });

  router.delete('/customers/:id', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Customer not found.' });
    db.prepare('UPDATE customers SET is_archived = 1, updated_at = ? WHERE id = ?').run(nowIso(), existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'customer.archived', 'customer', existing.id, {});
    res.json({ archived: true, id: existing.id });
  });

  router.get('/customers/:id/documents', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const cust = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!);
    if (!cust) return res.status(404).json({ detail: 'Customer not found.' });
    const invoices = db
      .prepare('SELECT id, invoice_number AS documentNumber, issue_date AS issueDate, grand_total AS grandTotal, amount_paid AS amountPaid, status FROM invoices WHERE customer_id = ? AND organization_id = ? ORDER BY created_at DESC')
      .all(req.params.id, req.orgId!);
    const quotations = db
      .prepare('SELECT id, quotation_number AS documentNumber, issue_date AS issueDate, grand_total AS grandTotal, status FROM quotations WHERE customer_id = ? AND organization_id = ? ORDER BY created_at DESC')
      .all(req.params.id, req.orgId!);
    res.json({ invoices, quotations });
  });

  // ==========================
  // PRODUCTS
  // ==========================
  router.get('/products', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const search = String(req.query.search || '').trim().toLowerCase();
    const category = String(req.query.category || '').trim();
    const includeArchived = req.query.includeArchived === 'true';

    let sql = 'SELECT * FROM products WHERE organization_id = ?';
    const params: any[] = [req.orgId!];
    if (!includeArchived) sql += ' AND is_archived = 0';
    if (category) {
      sql += ' AND category_name = ?';
      params.push(category);
    }
    sql += ' ORDER BY created_at DESC';

    let rows = db.prepare(sql).all(...params) as any[];
    if (search) {
      rows = rows.filter(
        (p) =>
          p.product_name.toLowerCase().includes(search) ||
          p.product_code.toLowerCase().includes(search) ||
          (p.hsn_sac || '').toLowerCase().includes(search)
      );
    }

    const categories = db
      .prepare('SELECT DISTINCT category_name AS name FROM products WHERE organization_id = ? AND category_name IS NOT NULL ORDER BY category_name')
      .all(req.orgId!)
      .map((r: any) => r.name);

    res.json({
      categories,
      items: rows.map((p) => ({
        id: p.id,
        productName: p.product_name,
        productCode: p.product_code,
        description: p.description,
        hsnSac: p.hsn_sac,
        unit: p.unit,
        price: Number(p.price),
        gstRate: Number(p.gst_rate),
        category: p.category_name || 'General',
        taxInclusive: Boolean(p.tax_inclusive),
        isArchived: Boolean(p.is_archived),
        createdAt: p.created_at,
      })),
    });
  });

  router.post('/products', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const b = req.body || {};
    if (!b.productName || !b.productCode || b.price === undefined) {
      return res.status(400).json({ detail: 'productName, productCode, and price are required.' });
    }
    const ts = nowIso();
    const id = newId();
    const catName = String(b.category || 'General').trim();
    let catRow = db.prepare('SELECT id FROM product_categories WHERE organization_id = ? AND name = ?').get(req.orgId!, catName) as any;
    if (!catRow) {
      const cid = newId();
      db.prepare('INSERT INTO product_categories (id, organization_id, name) VALUES (?, ?, ?)').run(cid, req.orgId!, catName);
      catRow = { id: cid };
    }
    try {
      db.prepare(`
        INSERT INTO products (
          id, organization_id, category_id, category_name, product_name, product_code,
          description, hsn_sac, unit, price, gst_rate, tax_inclusive, is_archived, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
      `).run(
        id,
        req.orgId!,
        catRow.id,
        catName,
        String(b.productName).trim(),
        String(b.productCode).trim().toUpperCase(),
        String(b.description || '').trim(),
        String(b.hsnSac || '').trim(),
        String(b.unit || 'Nos').trim(),
        Number(b.price),
        Number(b.gstRate ?? 18),
        b.taxInclusive ? 1 : 0,
        ts,
        ts
      );
    } catch (err: any) {
      if (String(err.message).includes('UNIQUE')) {
        return res.status(409).json({ detail: 'A product with this code already exists.' });
      }
      throw err;
    }
    writeAuditLog(req.orgId!, req.user!.id, 'product.created', 'product', id, { name: b.productName });
    const row = db.prepare('SELECT * FROM products WHERE id = ?').get(id) as any;
    res.status(201).json({
      id: row.id,
      productName: row.product_name,
      productCode: row.product_code,
      description: row.description,
      hsnSac: row.hsn_sac,
      unit: row.unit,
      price: Number(row.price),
      gstRate: Number(row.gst_rate),
      category: row.category_name,
      taxInclusive: Boolean(row.tax_inclusive),
      isArchived: Boolean(row.is_archived),
    });
  });

  router.put('/products/:id', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM products WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Product not found.' });
    const b = req.body || {};
    db.prepare(`
      UPDATE products
      SET product_name = COALESCE(?, product_name),
          product_code = COALESCE(?, product_code),
          description = COALESCE(?, description),
          hsn_sac = COALESCE(?, hsn_sac),
          unit = COALESCE(?, unit),
          price = COALESCE(?, price),
          gst_rate = COALESCE(?, gst_rate),
          category_name = COALESCE(?, category_name),
          tax_inclusive = COALESCE(?, tax_inclusive),
          is_archived = COALESCE(?, is_archived),
          updated_at = ?
      WHERE id = ?
    `).run(
      b.productName ?? null,
      b.productCode ? String(b.productCode).toUpperCase() : null,
      b.description ?? null,
      b.hsnSac ?? null,
      b.unit ?? null,
      b.price !== undefined ? Number(b.price) : null,
      b.gstRate !== undefined ? Number(b.gstRate) : null,
      b.category ?? null,
      b.taxInclusive === undefined ? null : b.taxInclusive ? 1 : 0,
      b.isArchived === undefined ? null : b.isArchived ? 1 : 0,
      nowIso(),
      existing.id
    );
    writeAuditLog(req.orgId!, req.user!.id, 'product.updated', 'product', existing.id, {});
    const row = db.prepare('SELECT * FROM products WHERE id = ?').get(existing.id) as any;
    res.json({
      id: row.id,
      productName: row.product_name,
      productCode: row.product_code,
      description: row.description,
      hsnSac: row.hsn_sac,
      unit: row.unit,
      price: Number(row.price),
      gstRate: Number(row.gst_rate),
      category: row.category_name,
      taxInclusive: Boolean(row.tax_inclusive),
      isArchived: Boolean(row.is_archived),
    });
  });

  // ==========================
  // TAX PREVIEW (BACKEND VALIDATED)
  // ==========================
  router.post('/tax/calculate', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const biz = db.prepare('SELECT state FROM business_profiles WHERE organization_id = ?').get(req.orgId!) as any;
    const settings = db.prepare('SELECT round_off_enabled FROM organization_settings WHERE organization_id = ?').get(req.orgId!) as any;
    const body = req.body || {};
    const result = calculateDocumentTaxes({
      isGst: body.isGst !== false,
      businessState: biz?.state || 'Gujarat',
      placeOfSupply: body.placeOfSupply || biz?.state || 'Gujarat',
      documentDiscountAmount: body.documentDiscountAmount || 0,
      roundOffEnabled: settings ? Boolean(settings.round_off_enabled) : true,
      items: Array.isArray(body.items) ? body.items : [],
    });
    res.json(result);
  });

  // ==========================
  // INVOICES
  // ==========================
  router.get('/invoices', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const status = String(req.query.status || '').trim();
    const search = String(req.query.search || '').trim().toLowerCase();

    let sql = `
      SELECT i.*, c.business_name AS customerBusinessName, c.customer_name AS customerContactName,
             u.full_name AS createdByName
      FROM invoices i
      JOIN customers c ON c.id = i.customer_id
      LEFT JOIN users u ON u.id = i.created_by
      WHERE i.organization_id = ?
    `;
    const params: any[] = [req.orgId!];
    if (status && status !== 'All') {
      sql += ' AND i.status = ?';
      params.push(status);
    }
    sql += ' ORDER BY i.created_at DESC';

    let rows = db.prepare(sql).all(...params) as any[];
    if (search) {
      rows = rows.filter(
        (r) =>
          r.invoice_number.toLowerCase().includes(search) ||
          (r.customerBusinessName || '').toLowerCase().includes(search) ||
          (r.customerContactName || '').toLowerCase().includes(search)
      );
    }

    res.json({
      items: rows.map((r) => ({
        id: r.id,
        invoiceNumber: r.invoice_number,
        customerId: r.customer_id,
        customerName: r.customerBusinessName || r.customerContactName,
        templateId: r.template_id,
        status: r.status,
        isGst: Boolean(r.is_gst),
        issueDate: r.issue_date,
        dueDate: r.due_date,
        placeOfSupply: r.place_of_supply,
        subtotal: Number(r.subtotal),
        taxTotal: Number(r.tax_total),
        grandTotal: Number(r.grand_total),
        amountPaid: Number(r.amount_paid),
        createdByName: r.createdByName || 'System',
        createdAt: r.created_at,
        issuedAt: r.issued_at,
      })),
    });
  });

  router.post('/invoices', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const b = req.body || {};
    if (!b.customerId || !b.templateId || !Array.isArray(b.items) || b.items.length === 0) {
      return res.status(400).json({ detail: 'customerId, templateId, and at least 1 line item are required.' });
    }
    const cust = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(b.customerId, req.orgId!) as any;
    if (!cust) return res.status(404).json({ detail: 'Customer not found in organization.' });

    const tplRow = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(b.templateId, req.orgId!) as any;
    if (!tplRow) return res.status(404).json({ detail: 'Template not found in organization.' });
    const tpl = hydrateTemplate(tplRow)!;

    const biz = db.prepare('SELECT * FROM business_profiles WHERE organization_id = ?').get(req.orgId!) as any;
    const settings = db.prepare('SELECT * FROM organization_settings WHERE organization_id = ?').get(req.orgId!) as any;
    const isGst = b.isGst !== undefined ? Boolean(b.isGst) : tpl.documentType !== 'non_gst_invoice';
    const placeOfSupply = String(b.placeOfSupply || cust.state || biz?.state || 'Gujarat');

    const calc = calculateDocumentTaxes({
      isGst,
      businessState: biz?.state || 'Gujarat',
      placeOfSupply,
      documentDiscountAmount: b.documentDiscountAmount || 0,
      roundOffEnabled: settings ? Boolean(settings.round_off_enabled) : true,
      items: b.items,
    });

    const issueImmediately = Boolean(b.issueImmediately);
    const ts = nowIso();
    const invId = newId();
    const issueDate = b.issueDate || ts.slice(0, 10);
    const dueDate = b.dueDate || issueDate;

    const invoiceNumber = issueImmediately
      ? allocateDocumentNumber(req.orgId!, 'invoice')
      : `DRAFT-${invId.slice(0, 8).toUpperCase()}`;

    const rawCustomFields = b.customFields && typeof b.customFields === 'object' ? b.customFields : {};
    const resolvedCustomFields = resolveBoundCustomValues({
      formFields: tpl.formFields,
      bindings: tpl.bindings,
      values: rawCustomFields,
      contextData: { subtotal: calc.subtotal, discount: calc.totalDiscount },
    });

    const snapshot = {
      business: {
        businessName: biz?.business_name || 'Business',
        gstin: biz?.gstin || '',
        phone: biz?.phone || '',
        email: biz?.email || '',
        address: biz?.address || '',
        state: biz?.state || 'Gujarat',
        logoUrl: biz?.logo_url || '',
        upiId: biz?.upi_id || '',
        bankDetails: biz?.bank_details || '',
        defaultTerms: biz?.default_terms || '',
      },
      customer: {
        id: cust.id,
        customerName: cust.business_name || cust.customer_name,
        contactName: cust.customer_name,
        phone: cust.phone,
        email: cust.email,
        gstin: cust.gstin,
        billingAddress: cust.billing_address,
        shippingAddress: cust.shipping_address,
        state: cust.state,
      },
      meta: {
        issueDate,
        dueDate,
        placeOfSupply,
        paymentMode: resolvedCustomFields.payment_mode ?? b.paymentMode ?? '',
        referenceNumber: resolvedCustomFields.reference_number ?? '',
        termsAndConditions: b.notes || biz?.default_terms || '',
      },
      customFields: resolvedCustomFields,
      items: calc.items,
      totals: calc,
      taxBreakdowns: calc.taxBreakdowns,
      isGst,
      templateVersion: tpl.currentVersion,
    };

    const status = issueImmediately ? 'Issued' : 'Draft';
    db.prepare(`
      INSERT INTO invoices (
        id, organization_id, customer_id, template_id, template_version_id,
        invoice_number, status, is_gst, issue_date, due_date, place_of_supply,
        subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total,
        tax_total, round_off, grand_total, amount_paid, amount_in_words,
        custom_fields_json, snapshot_json, notes, created_by, issued_at, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      invId, req.orgId!, cust.id, tpl.id, tpl.currentVersionId,
      invoiceNumber, status, isGst ? 1 : 0, issueDate, dueDate, placeOfSupply,
      calc.subtotal, calc.totalDiscount, calc.taxableTotal, calc.cgstTotal, calc.sgstTotal, calc.igstTotal,
      calc.totalTax, calc.roundOff, calc.grandTotal, calc.amountInWords,
      JSON.stringify(rawCustomFields), JSON.stringify(snapshot), String(b.notes || ''), req.user!.id,
      issueImmediately ? ts : null, ts, ts
    );

    for (const item of calc.items) {
      db.prepare(`
        INSERT INTO invoice_items (
          id, invoice_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
          discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
          igst_amount, total_tax, line_total, tax_inclusive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        newId(), invId, item.productId, item.name, item.code, item.hsnSac, item.unit,
        item.quantity, item.unitPrice, item.discountPercent, item.discountAmount,
        item.taxableValue, item.gstRate, item.cgstAmount, item.sgstAmount, item.igstAmount,
        item.totalTax, item.lineTotal, item.taxInclusive ? 1 : 0
      );
    }

    for (const tb of calc.taxBreakdowns) {
      db.prepare(`
        INSERT INTO invoice_tax_breakdowns (
          id, invoice_id, hsn_sac, gst_rate, taxable_value, cgst_amount, sgst_amount, igst_amount, total_tax
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(newId(), invId, tb.hsnSac, tb.gstRate, tb.taxableValue, tb.cgstAmount, tb.sgstAmount, tb.igstAmount, tb.totalTax);
    }

    writeAuditLog(req.orgId!, req.user!.id, issueImmediately ? 'invoice.issued' : 'invoice.draft_created', 'invoice', invId, {
      invoiceNumber,
      grandTotal: calc.grandTotal,
    });

    res.status(201).json({
      id: invId,
      invoiceNumber,
      status,
      grandTotal: calc.grandTotal,
      customFields: rawCustomFields,
      snapshot,
    });
  });

  router.get('/invoices/:id', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const row = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!row) return res.status(404).json({ detail: 'Invoice not found.' });
    const ver = db.prepare('SELECT * FROM template_versions WHERE id = ?').get(row.template_version_id) as any;
    const files = db
      .prepare('SELECT id, file_name AS fileName, size_bytes AS sizeBytes, created_at AS createdAt FROM document_files WHERE document_id = ? ORDER BY created_at DESC')
      .all(row.id);

    res.json({
      id: row.id,
      invoiceNumber: row.invoice_number,
      customerId: row.customer_id,
      templateId: row.template_id,
      templateVersionId: row.template_version_id,
      status: row.status,
      isGst: Boolean(row.is_gst),
      issueDate: row.issue_date,
      dueDate: row.due_date,
      placeOfSupply: row.place_of_supply,
      subtotal: Number(row.subtotal),
      discountTotal: Number(row.discount_total),
      taxableTotal: Number(row.taxable_total),
      cgstTotal: Number(row.cgst_total),
      sgstTotal: Number(row.sgst_total),
      igstTotal: Number(row.igst_total),
      taxTotal: Number(row.tax_total),
      roundOff: Number(row.round_off),
      grandTotal: Number(row.grand_total),
      amountPaid: Number(row.amount_paid),
      amountInWords: row.amount_in_words,
      notes: row.notes || '',
      customFields: JSON.parse(row.custom_fields_json || '{}'),
      snapshot: JSON.parse(row.snapshot_json),
      templateVersion: ver
        ? {
            paperConfig: JSON.parse(ver.paper_config_json),
            formFields: JSON.parse(ver.form_fields_json),
            documentElements: JSON.parse(ver.document_elements_json),
            bindings: JSON.parse(ver.bindings_json),
            styling: JSON.parse(ver.styling_json),
          }
        : null,
      files,
      issuedAt: row.issued_at,
      createdAt: row.created_at,
    });
  });

  // Draft invoices can be updated cleanly; Issued financial invoices remain immutable (409)
  router.put('/invoices/:id', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Invoice not found.' });
    if (existing.status !== 'Draft') {
      return res.status(409).json({
        detail: 'Issued financial invoices are immutable and cannot be edited. Cancel and re-issue if corrections are needed.',
      });
    }

    const b = req.body || {};
    const targetCustomerId = b.customerId || existing.customer_id;
    const targetTemplateId = b.templateId || existing.template_id;
    const cust = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(targetCustomerId, req.orgId!) as any;
    if (!cust) return res.status(404).json({ detail: 'Customer not found in organization.' });

    const tplRow = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(targetTemplateId, req.orgId!) as any;
    if (!tplRow) return res.status(404).json({ detail: 'Template not found in organization.' });
    const tpl = hydrateTemplate(tplRow)!;

    const existingSnapshot = JSON.parse(existing.snapshot_json || '{}');
    const targetItems = Array.isArray(b.items) ? b.items : existingSnapshot.items || [];
    if (!Array.isArray(targetItems) || targetItems.length === 0) {
      return res.status(400).json({ detail: 'At least 1 line item is required.' });
    }

    const biz = db.prepare('SELECT * FROM business_profiles WHERE organization_id = ?').get(req.orgId!) as any;
    const settings = db.prepare('SELECT * FROM organization_settings WHERE organization_id = ?').get(req.orgId!) as any;
    const isGst = b.isGst !== undefined ? Boolean(b.isGst) : Boolean(existing.is_gst);
    const placeOfSupply = String(b.placeOfSupply || existing.place_of_supply || cust.state || biz?.state || 'Gujarat');
    const docDiscount = b.documentDiscountAmount !== undefined
      ? Number(b.documentDiscountAmount || 0)
      : Number(existingSnapshot?.totals?.documentDiscountAmount || 0);

    const calc = calculateDocumentTaxes({
      isGst,
      businessState: biz?.state || 'Gujarat',
      placeOfSupply,
      documentDiscountAmount: docDiscount,
      roundOffEnabled: settings ? Boolean(settings.round_off_enabled) : true,
      items: targetItems,
    });

    const rawCustomFields = b.customFields && typeof b.customFields === 'object'
      ? b.customFields
      : JSON.parse(existing.custom_fields_json || '{}');
    const resolvedCustomFields = resolveBoundCustomValues({
      formFields: tpl.formFields,
      bindings: tpl.bindings,
      values: rawCustomFields,
      contextData: { subtotal: calc.subtotal, discount: calc.totalDiscount },
    });

    const issueDate = b.issueDate || existing.issue_date;
    const dueDate = b.dueDate || existing.due_date;
    const notes = b.notes !== undefined ? String(b.notes || '') : String(existing.notes || '');
    const issueImmediately = Boolean(b.issueImmediately);
    const ts = nowIso();
    const invoiceNumber = issueImmediately
      ? allocateDocumentNumber(req.orgId!, 'invoice')
      : existing.invoice_number;
    const status = issueImmediately ? 'Issued' : 'Draft';

    const snapshot = {
      business: {
        businessName: biz?.business_name || 'Business',
        gstin: biz?.gstin || '',
        phone: biz?.phone || '',
        email: biz?.email || '',
        address: biz?.address || '',
        state: biz?.state || 'Gujarat',
        logoUrl: biz?.logo_url || '',
        upiId: biz?.upi_id || '',
        bankDetails: biz?.bank_details || '',
        defaultTerms: biz?.default_terms || '',
      },
      customer: {
        id: cust.id,
        customerName: cust.business_name || cust.customer_name,
        contactName: cust.customer_name,
        phone: cust.phone,
        email: cust.email,
        gstin: cust.gstin,
        billingAddress: cust.billing_address,
        shippingAddress: cust.shipping_address,
        state: cust.state,
      },
      meta: {
        issueDate,
        dueDate,
        placeOfSupply,
        paymentMode: resolvedCustomFields.payment_mode ?? b.paymentMode ?? '',
        referenceNumber: resolvedCustomFields.reference_number ?? '',
        termsAndConditions: notes || biz?.default_terms || '',
      },
      customFields: resolvedCustomFields,
      items: calc.items,
      totals: calc,
      taxBreakdowns: calc.taxBreakdowns,
      isGst,
      templateVersion: tpl.currentVersion,
    };

    db.exec('BEGIN IMMEDIATE;');
    try {
      db.prepare(`
        UPDATE invoices SET
          customer_id = ?, template_id = ?, template_version_id = ?,
          invoice_number = ?, status = ?, is_gst = ?, issue_date = ?, due_date = ?, place_of_supply = ?,
          subtotal = ?, discount_total = ?, taxable_total = ?, cgst_total = ?, sgst_total = ?, igst_total = ?,
          tax_total = ?, round_off = ?, grand_total = ?, amount_in_words = ?,
          custom_fields_json = ?, snapshot_json = ?, notes = ?,
          issued_at = COALESCE(?, issued_at), updated_at = ?
        WHERE id = ? AND organization_id = ?
      `).run(
        cust.id, tpl.id, tpl.currentVersionId,
        invoiceNumber, status, isGst ? 1 : 0, issueDate, dueDate, placeOfSupply,
        calc.subtotal, calc.totalDiscount, calc.taxableTotal, calc.cgstTotal, calc.sgstTotal, calc.igstTotal,
        calc.totalTax, calc.roundOff, calc.grandTotal, calc.amountInWords,
        JSON.stringify(rawCustomFields), JSON.stringify(snapshot), notes,
        issueImmediately ? ts : null, ts, existing.id, req.orgId!
      );

      db.prepare('DELETE FROM invoice_items WHERE invoice_id = ?').run(existing.id);
      for (const item of calc.items) {
        db.prepare(`
          INSERT INTO invoice_items (
            id, invoice_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
            discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
            igst_amount, total_tax, line_total, tax_inclusive
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        `).run(
          newId(), existing.id, item.productId, item.name, item.code, item.hsnSac, item.unit,
          item.quantity, item.unitPrice, item.discountPercent, item.discountAmount,
          item.taxableValue, item.gstRate, item.cgstAmount, item.sgstAmount, item.igstAmount,
          item.totalTax, item.lineTotal, item.taxInclusive ? 1 : 0
        );
      }

      db.prepare('DELETE FROM invoice_tax_breakdowns WHERE invoice_id = ?').run(existing.id);
      for (const tb of calc.taxBreakdowns) {
        db.prepare(`
          INSERT INTO invoice_tax_breakdowns (
            id, invoice_id, hsn_sac, gst_rate, taxable_value, cgst_amount, sgst_amount, igst_amount, total_tax
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        `).run(newId(), existing.id, tb.hsnSac, tb.gstRate, tb.taxableValue, tb.cgstAmount, tb.sgstAmount, tb.igstAmount, tb.totalTax);
      }
      db.exec('COMMIT;');
    } catch (err) {
      db.exec('ROLLBACK;');
      throw err;
    }

    writeAuditLog(req.orgId!, req.user!.id, issueImmediately ? 'invoice.issued' : 'invoice.draft_updated', 'invoice', existing.id, {
      invoiceNumber,
      grandTotal: calc.grandTotal,
    });

    res.json({
      id: existing.id,
      invoiceNumber,
      status,
      grandTotal: calc.grandTotal,
      customFields: rawCustomFields,
      snapshot,
    });
  });

  router.post('/invoices/:id/issue', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Invoice not found.' });
    if (existing.status !== 'Draft') {
      return res.status(409).json({ detail: 'Only Draft invoices can be issued.' });
    }
    const ts = nowIso();
    const officialNum = allocateDocumentNumber(req.orgId!, 'invoice');
    db.prepare('UPDATE invoices SET invoice_number = ?, status = ?, issued_at = ?, updated_at = ? WHERE id = ?')
      .run(officialNum, 'Issued', ts, ts, existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'invoice.issued', 'invoice', existing.id, { invoiceNumber: officialNum });
    res.json({ id: existing.id, invoiceNumber: officialNum, status: 'Issued', issuedAt: ts });
  });

  router.post('/invoices/:id/cancel', requireAuth, requireOrgMembership(ADMIN_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Invoice not found.' });
    if (existing.status === 'Cancelled') return res.status(409).json({ detail: 'Invoice is already cancelled.' });
    db.prepare('UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?').run('Cancelled', nowIso(), existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'invoice.cancelled', 'invoice', existing.id, { invoiceNumber: existing.invoice_number });
    res.json({ id: existing.id, status: 'Cancelled' });
  });

  router.post('/invoices/:id/payments', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Invoice not found.' });
    if (existing.status === 'Draft' || existing.status === 'Cancelled') {
      return res.status(409).json({ detail: 'Cannot record payment on Draft or Cancelled invoices.' });
    }
    const addAmount = Number(req.body?.amount || 0);
    if (!Number.isFinite(addAmount) || addAmount <= 0) {
      return res.status(400).json({ detail: 'Payment amount must be greater than 0.' });
    }
    const newPaid = Math.min(Number(existing.grand_total), Math.round((Number(existing.amount_paid) + addAmount) * 100) / 100);
    const newStatus = newPaid >= Number(existing.grand_total) ? 'Paid' : 'Partially Paid';
    db.prepare('UPDATE invoices SET amount_paid = ?, status = ?, updated_at = ? WHERE id = ?')
      .run(newPaid, newStatus, nowIso(), existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'invoice.payment_recorded', 'invoice', existing.id, {
      amount: addAmount,
      amountPaid: newPaid,
      status: newStatus,
    });
    res.json({ id: existing.id, amountPaid: newPaid, status: newStatus });
  });

  // ==========================
  // QUOTATIONS
  // ==========================
  router.get('/quotations', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const status = String(req.query.status || '').trim();
    const search = String(req.query.search || '').trim().toLowerCase();

    let sql = `
      SELECT q.*, c.business_name AS customerBusinessName, c.customer_name AS customerContactName,
             u.full_name AS createdByName
      FROM quotations q
      JOIN customers c ON c.id = q.customer_id
      LEFT JOIN users u ON u.id = q.created_by
      WHERE q.organization_id = ?
    `;
    const params: any[] = [req.orgId!];
    if (status && status !== 'All') {
      sql += ' AND q.status = ?';
      params.push(status);
    }
    sql += ' ORDER BY q.created_at DESC';

    let rows = db.prepare(sql).all(...params) as any[];
    if (search) {
      rows = rows.filter(
        (r) =>
          r.quotation_number.toLowerCase().includes(search) ||
          (r.customerBusinessName || '').toLowerCase().includes(search)
      );
    }
    res.json({
      items: rows.map((r) => ({
        id: r.id,
        quotationNumber: r.quotation_number,
        customerId: r.customer_id,
        customerName: r.customerBusinessName || r.customerContactName,
        templateId: r.template_id,
        status: r.status,
        isGst: Boolean(r.is_gst),
        issueDate: r.issue_date,
        validUntil: r.valid_until,
        grandTotal: Number(r.grand_total),
        convertedInvoiceId: r.converted_invoice_id,
        createdByName: r.createdByName || 'System',
        createdAt: r.created_at,
      })),
    });
  });

  router.post('/quotations', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const b = req.body || {};
    if (!b.customerId || !b.templateId || !Array.isArray(b.items) || b.items.length === 0) {
      return res.status(400).json({ detail: 'customerId, templateId, and items are required.' });
    }
    const cust = db.prepare('SELECT * FROM customers WHERE id = ? AND organization_id = ?').get(b.customerId, req.orgId!) as any;
    if (!cust) return res.status(404).json({ detail: 'Customer not found.' });
    const tplRow = db.prepare('SELECT * FROM templates WHERE id = ? AND organization_id = ?').get(b.templateId, req.orgId!) as any;
    if (!tplRow) return res.status(404).json({ detail: 'Template not found.' });
    const tpl = hydrateTemplate(tplRow)!;

    const biz = db.prepare('SELECT * FROM business_profiles WHERE organization_id = ?').get(req.orgId!) as any;
    const isGst = b.isGst !== undefined ? Boolean(b.isGst) : true;
    const placeOfSupply = String(b.placeOfSupply || cust.state || biz?.state || 'Gujarat');

    const calc = calculateDocumentTaxes({
      isGst,
      businessState: biz?.state || 'Gujarat',
      placeOfSupply,
      documentDiscountAmount: b.documentDiscountAmount || 0,
      items: b.items,
    });

    const ts = nowIso();
    const qId = newId();
    const issueDate = b.issueDate || ts.slice(0, 10);
    const validUntil = b.validUntil || issueDate;
    const status = ['Draft', 'Sent', 'Accepted', 'Rejected', 'Expired'].includes(b.status) ? b.status : 'Draft';
    const quotationNumber = allocateDocumentNumber(req.orgId!, 'quotation');
    const rawCustomFields = b.customFields && typeof b.customFields === 'object' ? b.customFields : {};
    const resolvedCustomFields = resolveBoundCustomValues({
      formFields: tpl.formFields,
      bindings: tpl.bindings,
      values: rawCustomFields,
      contextData: { subtotal: calc.subtotal, discount: calc.totalDiscount },
    });

    const snapshot = {
      business: {
        businessName: biz?.business_name || 'Business',
        gstin: biz?.gstin || '',
        phone: biz?.phone || '',
        email: biz?.email || '',
        address: biz?.address || '',
        state: biz?.state || 'Gujarat',
        logoUrl: biz?.logo_url || '',
        defaultTerms: biz?.default_terms || '',
      },
      customer: {
        id: cust.id,
        customerName: cust.business_name || cust.customer_name,
        contactName: cust.customer_name,
        phone: cust.phone,
        email: cust.email,
        gstin: cust.gstin,
        billingAddress: cust.billing_address,
        state: cust.state,
      },
      meta: {
        issueDate,
        validUntil,
        placeOfSupply,
        paymentMode: resolvedCustomFields.payment_mode ?? 'As per quotation terms',
        referenceNumber: resolvedCustomFields.reference_number ?? '',
        termsAndConditions: b.notes || biz?.default_terms || '',
      },
      customFields: resolvedCustomFields,
      items: calc.items,
      totals: calc,
      taxBreakdowns: calc.taxBreakdowns,
      isGst,
    };

    db.prepare(`
      INSERT INTO quotations (
        id, organization_id, customer_id, template_id, template_version_id,
        quotation_number, status, is_gst, issue_date, valid_until, place_of_supply,
        subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total,
        tax_total, round_off, grand_total, amount_in_words, custom_fields_json,
        snapshot_json, created_by, created_at, updated_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      qId, req.orgId!, cust.id, tpl.id, tpl.currentVersionId,
      quotationNumber, status, isGst ? 1 : 0, issueDate, validUntil, placeOfSupply,
      calc.subtotal, calc.totalDiscount, calc.taxableTotal, calc.cgstTotal, calc.sgstTotal, calc.igstTotal,
      calc.totalTax, calc.roundOff, calc.grandTotal, calc.amountInWords,
      JSON.stringify(rawCustomFields), JSON.stringify(snapshot), req.user!.id, ts, ts
    );

    for (const item of calc.items) {
      db.prepare(`
        INSERT INTO quotation_items (
          id, quotation_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
          discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
          igst_amount, total_tax, line_total, tax_inclusive
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        newId(), qId, item.productId, item.name, item.code, item.hsnSac, item.unit,
        item.quantity, item.unitPrice, item.discountPercent, item.discountAmount,
        item.taxableValue, item.gstRate, item.cgstAmount, item.sgstAmount, item.igstAmount,
        item.totalTax, item.lineTotal, item.taxInclusive ? 1 : 0
      );
    }

    writeAuditLog(req.orgId!, req.user!.id, 'quotation.created', 'quotation', qId, { quotationNumber, grandTotal: calc.grandTotal });
    res.status(201).json({ id: qId, quotationNumber, status, grandTotal: calc.grandTotal, snapshot });
  });

  router.get('/quotations/:id', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const row = db.prepare('SELECT * FROM quotations WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!row) return res.status(404).json({ detail: 'Quotation not found.' });
    const ver = db.prepare('SELECT * FROM template_versions WHERE id = ?').get(row.template_version_id) as any;
    res.json({
      id: row.id,
      quotationNumber: row.quotation_number,
      customerId: row.customer_id,
      templateId: row.template_id,
      status: row.status,
      isGst: Boolean(row.is_gst),
      issueDate: row.issue_date,
      validUntil: row.valid_until,
      grandTotal: Number(row.grand_total),
      convertedInvoiceId: row.converted_invoice_id,
      snapshot: JSON.parse(row.snapshot_json),
      templateVersion: ver
        ? {
            paperConfig: JSON.parse(ver.paper_config_json),
            formFields: JSON.parse(ver.form_fields_json),
            documentElements: JSON.parse(ver.document_elements_json),
            bindings: JSON.parse(ver.bindings_json),
            styling: JSON.parse(ver.styling_json),
          }
        : null,
    });
  });

  router.post('/quotations/:id/issue', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const existing = db.prepare('SELECT * FROM quotations WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!existing) return res.status(404).json({ detail: 'Quotation not found.' });
    const nextStatus = req.body?.status && ['Sent', 'Accepted', 'Rejected', 'Expired'].includes(req.body.status)
      ? req.body.status
      : 'Sent';
    db.prepare('UPDATE quotations SET status = ?, updated_at = ? WHERE id = ?').run(nextStatus, nowIso(), existing.id);
    writeAuditLog(req.orgId!, req.user!.id, 'quotation.status_updated', 'quotation', existing.id, { status: nextStatus });
    res.json({ id: existing.id, status: nextStatus });
  });

  router.post('/quotations/:id/convert', requireAuth, requireOrgMembership(WRITE_ROLES), (req: AuthedRequest, res: Response) => {
    const quo = db.prepare('SELECT * FROM quotations WHERE id = ? AND organization_id = ?').get(req.params.id, req.orgId!) as any;
    if (!quo) return res.status(404).json({ detail: 'Quotation not found.' });
    if (quo.status !== 'Accepted') {
      return res.status(409).json({ detail: 'Only Accepted quotations can be converted into invoices.' });
    }
    if (quo.converted_invoice_id) {
      return res.status(409).json({
        detail: 'This quotation has already been converted to an invoice.',
        invoiceId: quo.converted_invoice_id,
      });
    }

    const qItems = db.prepare('SELECT * FROM quotation_items WHERE quotation_id = ?').all(quo.id) as any[];
    // Pick an invoice template in the org (prefer GST invoice template)
    let invTpl = db
      .prepare("SELECT * FROM templates WHERE organization_id = ? AND document_type = 'gst_invoice' AND is_archived = 0 LIMIT 1")
      .get(req.orgId!) as any;
    if (!invTpl) invTpl = db.prepare('SELECT * FROM templates WHERE id = ?').get(quo.template_id) as any;
    const hydratedTpl = hydrateTemplate(invTpl)!;

    const ts = nowIso();
    const invId = newId();
    const invoiceNumber = allocateDocumentNumber(req.orgId!, 'invoice');
    const issueDate = ts.slice(0, 10);
    const dueDate = new Date(Date.now() + 15 * 86400000).toISOString().slice(0, 10);

    const snapshot = JSON.parse(quo.snapshot_json);
    snapshot.meta = {
      ...(snapshot.meta || {}),
      issueDate,
      dueDate,
      convertedFromQuotation: quo.quotation_number,
    };

    db.exec('BEGIN IMMEDIATE;');
    try {
      db.prepare(`
        INSERT INTO invoices (
          id, organization_id, customer_id, template_id, template_version_id,
          invoice_number, status, is_gst, issue_date, due_date, place_of_supply,
          subtotal, discount_total, taxable_total, cgst_total, sgst_total, igst_total,
          tax_total, round_off, grand_total, amount_paid, amount_in_words,
          custom_fields_json, snapshot_json, notes, source_quotation_id, created_by, issued_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 'Issued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        invId, req.orgId!, quo.customer_id, hydratedTpl.id, hydratedTpl.currentVersionId,
        invoiceNumber, quo.is_gst, issueDate, dueDate, quo.place_of_supply,
        quo.subtotal, quo.discount_total, quo.taxable_total, quo.cgst_total, quo.sgst_total, quo.igst_total,
        quo.tax_total, quo.round_off, quo.grand_total, quo.amount_in_words,
        quo.custom_fields_json, JSON.stringify(snapshot), `Converted from ${quo.quotation_number}`,
        quo.id, req.user!.id, ts, ts, ts
      );

      for (const item of qItems) {
        db.prepare(`
          INSERT INTO invoice_items (
            id, invoice_id, product_id, name, code, hsn_sac, unit, quantity, unit_price,
            discount_percent, discount_amount, taxable_value, gst_rate, cgst_amount, sgst_amount,
            igst_amount, total_tax, line_total, tax_inclusive
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        `).run(
          newId(), invId, item.product_id, item.name, item.code, item.hsn_sac, item.unit,
          item.quantity, item.unit_price, item.discount_percent, item.discount_amount,
          item.taxable_value, item.gst_rate, item.cgst_amount, item.sgst_amount, item.igst_amount,
          item.total_tax, item.line_total, item.tax_inclusive
        );
      }

      db.prepare('UPDATE quotations SET converted_invoice_id = ?, updated_at = ? WHERE id = ?').run(invId, ts, quo.id);
      db.exec('COMMIT;');
    } catch (err) {
      db.exec('ROLLBACK;');
      throw err;
    }

    writeAuditLog(req.orgId!, req.user!.id, 'quotation.converted_to_invoice', 'quotation', quo.id, {
      quotationNumber: quo.quotation_number,
      invoiceId: invId,
      invoiceNumber,
    });
    res.status(201).json({ invoiceId: invId, invoiceNumber, sourceQuotationId: quo.id });
  });

  // ==========================
  // PDF DOCUMENTS & SHARING
  // ==========================
  async function renderAndStoreDocument(orgId: string, userId: string, docId: string, kindHint?: 'invoice' | 'quotation') {
    let docRow: any = null;
    let kind: 'invoice' | 'quotation' = 'invoice';
    if (!kindHint || kindHint === 'invoice') {
      docRow = db.prepare('SELECT * FROM invoices WHERE id = ? AND organization_id = ?').get(docId, orgId);
      if (docRow) kind = 'invoice';
    }
    if (!docRow && (!kindHint || kindHint === 'quotation')) {
      docRow = db.prepare('SELECT * FROM quotations WHERE id = ? AND organization_id = ?').get(docId, orgId);
      if (docRow) kind = 'quotation';
    }
    if (!docRow) return null;

    const docNum = kind === 'invoice' ? docRow.invoice_number : docRow.quotation_number;
    const ver = db.prepare('SELECT * FROM template_versions WHERE id = ?').get(docRow.template_version_id) as any;
    const snapshot = JSON.parse(docRow.snapshot_json);
    const pdfBuffer = await generateDocumentPdfBuffer({
      documentNumber: docNum,
      documentKind: kind,
      template: {
        paperConfig: ver ? JSON.parse(ver.paper_config_json) : { size: 'A4', widthMm: 210, heightMm: 297 },
        formFields: ver ? JSON.parse(ver.form_fields_json) : [],
        documentElements: ver ? JSON.parse(ver.document_elements_json) : [],
        bindings: ver ? JSON.parse(ver.bindings_json) : [],
        styling: ver ? JSON.parse(ver.styling_json) : {},
      },
      snapshot,
    });

    const fileName = `${docNum}.pdf`;
    const storageKey = `documents/${orgId}/${kind}s/${docNum}-${Date.now()}.pdf`;
    const saved = await storage.saveFile(storageKey, pdfBuffer, 'application/pdf');
    const fileId = newId();
    const ts = nowIso();

    db.prepare(`
      INSERT INTO document_files (
        id, organization_id, document_kind, document_id, document_number,
        storage_driver, storage_key, file_name, mime_type, size_bytes, created_by, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'application/pdf', ?, ?, ?)
    `).run(fileId, orgId, kind, docId, docNum, storage.driverName, saved.storageKey, fileName, saved.sizeBytes, userId, ts);

    writeAuditLog(orgId, userId, 'document.pdf_generated', kind, docId, { fileId, fileName, sizeBytes: saved.sizeBytes });
    return { fileId, fileName, sizeBytes: saved.sizeBytes, storageKey: saved.storageKey, buffer: pdfBuffer, docNum, kind, snapshot };
  }

  router.post('/documents/:id/generate', requireAuth, requireOrgMembership(), async (req: AuthedRequest, res: Response) => {
    const kindHint = req.body?.kind;
    const result = await renderAndStoreDocument(req.orgId!, req.user!.id, req.params.id, kindHint);
    if (!result) return res.status(404).json({ detail: 'Document not found.' });
    res.status(201).json({
      fileId: result.fileId,
      fileName: result.fileName,
      sizeBytes: result.sizeBytes,
      documentNumber: result.docNum,
      downloadUrl: `/api/v1/documents/${req.params.id}/download?kind=${result.kind}`,
    });
  });

  router.get('/documents/:id/download', requireAuth, requireOrgMembership(), async (req: AuthedRequest, res: Response) => {
    const kindHint = typeof req.query.kind === 'string' ? (req.query.kind as 'invoice' | 'quotation') : undefined;
    let fileRow = db
      .prepare('SELECT * FROM document_files WHERE document_id = ? AND organization_id = ? ORDER BY created_at DESC LIMIT 1')
      .get(req.params.id, req.orgId!) as any;

    let pdfBuffer: Buffer | null = null;
    let fileName = 'document.pdf';

    if (fileRow) {
      pdfBuffer = await storage.readFile(fileRow.storage_key);
      fileName = fileRow.file_name;
    }
    if (!pdfBuffer) {
      const rendered = await renderAndStoreDocument(req.orgId!, req.user!.id, req.params.id, kindHint);
      if (!rendered) return res.status(404).json({ detail: 'Document not found.' });
      pdfBuffer = rendered.buffer;
      fileName = rendered.fileName;
    }

    res.setHeader('Content-Type', 'application/pdf');
    res.setHeader('Content-Disposition', `attachment; filename="${fileName}"`);
    res.send(pdfBuffer);
  });

  router.post('/documents/:id/share', requireAuth, requireOrgMembership(), async (req: AuthedRequest, res: Response) => {
    const kindHint = req.body?.kind;
    const rendered = await renderAndStoreDocument(req.orgId!, req.user!.id, req.params.id, kindHint);
    if (!rendered) return res.status(404).json({ detail: 'Document not found.' });

    const settings = db.prepare('SELECT whatsapp_country_code FROM organization_settings WHERE organization_id = ?').get(req.orgId!) as any;
    const rawPhone = String(req.body?.phone || rendered.snapshot?.customer?.phone || '').replace(/[^0-9]/g, '');
    const cc = settings?.whatsapp_country_code || '91';
    const normalizedPhone = rawPhone.length === 10 ? `${cc}${rawPhone}` : rawPhone;

    const bizName = rendered.snapshot?.business?.businessName || 'Shree Enterprises';
    const custName = rendered.snapshot?.customer?.customerName || 'Customer';
    const total = Number(rendered.snapshot?.totals?.grandTotal || 0).toLocaleString('en-IN', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    const docLabel = rendered.kind === 'invoice' ? 'Invoice' : 'Quotation';
    const message = `Hello ${custName},\n\nPlease find your ${docLabel} *${rendered.docNum}* from *${bizName}* for *Rs. ${total}*.\n\nWe have prepared the PDF document (${rendered.fileName}) for attachment.\n\nThank you for your business!`;

    const whatsappUrl = normalizedPhone
      ? `https://wa.me/${normalizedPhone}?text=${encodeURIComponent(message)}`
      : `https://wa.me/?text=${encodeURIComponent(message)}`;

    db.prepare(`
      INSERT INTO document_shares (id, organization_id, document_kind, document_id, channel, recipient_phone, message_preview, shared_by, created_at)
      VALUES (?, ?, ?, ?, 'whatsapp', ?, ?, ?, ?)
    `).run(newId(), req.orgId!, rendered.kind, req.params.id, normalizedPhone, message, req.user!.id, nowIso());

    writeAuditLog(req.orgId!, req.user!.id, 'document.shared_whatsapp', rendered.kind, req.params.id, { phone: normalizedPhone });
    res.json({
      fileId: rendered.fileId,
      fileName: rendered.fileName,
      recipientPhone: normalizedPhone,
      message,
      whatsappUrl,
      note: 'WhatsApp URL opens a pre-filled chat. Attach the downloaded PDF manually in WhatsApp (WhatsApp Web URLs do not attach local files automatically).',
    });
  });

  // ==========================
  // BILL HISTORY & REPORTS
  // ==========================
  router.get('/history', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const typeFilter = String(req.query.type || 'all');
    const search = String(req.query.search || '').trim().toLowerCase();
    const statusFilter = String(req.query.status || 'All');
    const fromDate = String(req.query.from || '');
    const toDate = String(req.query.to || '');

    const invoices = typeFilter === 'quotations'
      ? []
      : (db.prepare(`
          SELECT i.id, 'invoice' AS docKind, i.invoice_number AS documentNumber, c.business_name AS customerName,
                 i.issue_date AS issueDate, i.grand_total AS amount, i.status, u.full_name AS createdBy, i.created_at AS createdAt
          FROM invoices i
          JOIN customers c ON c.id = i.customer_id
          LEFT JOIN users u ON u.id = i.created_by
          WHERE i.organization_id = ?
        `).all(req.orgId!) as any[]);

    const quotations = typeFilter === 'invoices'
      ? []
      : (db.prepare(`
          SELECT q.id, 'quotation' AS docKind, q.quotation_number AS documentNumber, c.business_name AS customerName,
                 q.issue_date AS issueDate, q.grand_total AS amount, q.status, u.full_name AS createdBy, q.created_at AS createdAt
          FROM quotations q
          JOIN customers c ON c.id = q.customer_id
          LEFT JOIN users u ON u.id = q.created_by
          WHERE q.organization_id = ?
        `).all(req.orgId!) as any[]);

    let combined = [...invoices, ...quotations].sort((a, b) => (b.issueDate || '').localeCompare(a.issueDate || ''));
    if (statusFilter !== 'All') combined = combined.filter((d) => d.status === statusFilter);
    if (fromDate) combined = combined.filter((d) => d.issueDate >= fromDate);
    if (toDate) combined = combined.filter((d) => d.issueDate <= toDate);
    if (search) {
      combined = combined.filter(
        (d) => d.documentNumber.toLowerCase().includes(search) || (d.customerName || '').toLowerCase().includes(search)
      );
    }

    res.json({ items: combined });
  });

  router.get('/reports/dashboard', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const orgId = req.orgId!;
    const invoices = db.prepare(`
      SELECT i.*, c.business_name AS customerName
      FROM invoices i
      JOIN customers c ON c.id = i.customer_id
      WHERE i.organization_id = ?
      ORDER BY i.created_at DESC
    `).all(orgId) as any[];

    const quotations = db.prepare(`
      SELECT q.*, c.business_name AS customerName
      FROM quotations q
      JOIN customers c ON c.id = q.customer_id
      WHERE q.organization_id = ?
      ORDER BY q.created_at DESC
    `).all(orgId) as any[];

    const customerCount = (db.prepare('SELECT COUNT(*) AS cnt FROM customers WHERE organization_id = ? AND is_archived = 0').get(orgId) as any).cnt;
    const templateCount = (db.prepare('SELECT COUNT(*) AS cnt FROM templates WHERE organization_id = ? AND is_archived = 0').get(orgId) as any).cnt;
    const productCount = (db.prepare('SELECT COUNT(*) AS cnt FROM products WHERE organization_id = ? AND is_archived = 0').get(orgId) as any).cnt;

    const validInvoices = invoices.filter((i) => i.status !== 'Cancelled');
    const totalRevenue = validInvoices.reduce((acc, i) => acc + Number(i.grand_total || 0), 0);
    const totalCollected = validInvoices.reduce((acc, i) => acc + Number(i.amount_paid || 0), 0);
    const pendingPayments = Math.max(0, totalRevenue - totalCollected);

    // Monthly revenue & invoice generation trends
    const monthMap = new Map<string, { month: string; revenue: number; collected: number; invoices: number }>();
    for (const inv of validInvoices) {
      const m = (inv.issue_date || '').slice(0, 7) || '2026-11';
      const entry = monthMap.get(m) || { month: m, revenue: 0, collected: 0, invoices: 0 };
      entry.revenue = Math.round((entry.revenue + Number(inv.grand_total || 0)) * 100) / 100;
      entry.collected = Math.round((entry.collected + Number(inv.amount_paid || 0)) * 100) / 100;
      entry.invoices += 1;
      monthMap.set(m, entry);
    }
    const monthlyTrends = Array.from(monthMap.values()).sort((a, b) => a.month.localeCompare(b.month));

    const statusCounts: Record<string, number> = {};
    for (const inv of invoices) {
      statusCounts[inv.status] = (statusCounts[inv.status] || 0) + 1;
    }
    const paymentStatusOverview = Object.entries(statusCounts).map(([name, value]) => ({ name, value }));

    const activities = db
      .prepare(`
        SELECT al.id, al.action, al.entity_type AS entityType, al.entity_id AS entityId,
               al.metadata_json AS metadataJson, al.created_at AS createdAt, u.full_name AS userName
        FROM audit_logs al
        LEFT JOIN users u ON u.id = al.user_id
        WHERE al.organization_id = ?
        ORDER BY al.created_at DESC
        LIMIT 8
      `)
      .all(orgId)
      .map((a: any) => ({ ...a, metadata: JSON.parse(a.metadataJson || '{}') }));

    res.json({
      stats: {
        totalInvoices: invoices.length,
        totalRevenue,
        pendingPayments,
        totalQuotations: quotations.length,
        totalCustomers: customerCount,
        totalTemplates: templateCount,
        totalProducts: productCount,
      },
      monthlyTrends,
      paymentStatusOverview,
      recentInvoices: invoices.slice(0, 5).map((i) => ({
        id: i.id,
        invoiceNumber: i.invoice_number,
        customerName: i.customerName,
        issueDate: i.issue_date,
        grandTotal: Number(i.grand_total),
        status: i.status,
      })),
      recentQuotations: quotations.slice(0, 5).map((q) => ({
        id: q.id,
        quotationNumber: q.quotation_number,
        customerName: q.customerName,
        issueDate: q.issue_date,
        grandTotal: Number(q.grand_total),
        status: q.status,
      })),
      recentActivities: activities,
    });
  });

  router.get('/reports/analytics', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const orgId = req.orgId!;
    const gstSummary = db
      .prepare(`
        SELECT itb.hsn_sac AS hsnSac, itb.gst_rate AS gstRate,
               SUM(itb.taxable_value) AS taxableValue,
               SUM(itb.cgst_amount) AS cgstAmount,
               SUM(itb.sgst_amount) AS sgstAmount,
               SUM(itb.igst_amount) AS igstAmount,
               SUM(itb.total_tax) AS totalTax
        FROM invoice_tax_breakdowns itb
        JOIN invoices i ON i.id = itb.invoice_id
        WHERE i.organization_id = ? AND i.status != 'Cancelled'
        GROUP BY itb.hsn_sac, itb.gst_rate
        ORDER BY taxableValue DESC
      `)
      .all(orgId);

    const topCustomers = db
      .prepare(`
        SELECT c.id, c.business_name AS customerName, COUNT(i.id) AS invoiceCount,
               SUM(i.grand_total) AS totalBilled, SUM(i.amount_paid) AS totalPaid
        FROM invoices i
        JOIN customers c ON c.id = i.customer_id
        WHERE i.organization_id = ? AND i.status != 'Cancelled'
        GROUP BY c.id, c.business_name
        ORDER BY totalBilled DESC
        LIMIT 10
      `)
      .all(orgId);

    const topProducts = db
      .prepare(`
        SELECT ii.name AS productName, ii.hsn_sac AS hsnSac, SUM(ii.quantity) AS totalQuantity,
               SUM(ii.line_total) AS totalRevenue
        FROM invoice_items ii
        JOIN invoices i ON i.id = ii.invoice_id
        WHERE i.organization_id = ? AND i.status != 'Cancelled'
        GROUP BY ii.name, ii.hsn_sac
        ORDER BY totalRevenue DESC
        LIMIT 10
      `)
      .all(orgId);

    res.json({ gstSummary, topCustomers, topProducts });
  });

  // Global search across org resources
  router.get('/search', requireAuth, requireOrgMembership(), (req: AuthedRequest, res: Response) => {
    const q = String(req.query.q || '').trim().toLowerCase();
    if (!q) return res.json({ results: [] });
    const orgId = req.orgId!;

    const invs = db
      .prepare('SELECT id, invoice_number AS title, status AS subtitle FROM invoices WHERE organization_id = ? AND LOWER(invoice_number) LIKE ? LIMIT 4')
      .all(orgId, `%${q}%`)
      .map((r: any) => ({ ...r, type: 'invoice', path: `/invoices/${r.id}` }));

    const custs = db
      .prepare('SELECT id, business_name AS title, phone AS subtitle FROM customers WHERE organization_id = ? AND is_archived = 0 AND (LOWER(business_name) LIKE ? OR LOWER(customer_name) LIKE ?) LIMIT 4')
      .all(orgId, `%${q}%`, `%${q}%`)
      .map((r: any) => ({ ...r, type: 'customer', path: `/customers` }));

    const prods = db
      .prepare('SELECT id, product_name AS title, product_code AS subtitle FROM products WHERE organization_id = ? AND is_archived = 0 AND (LOWER(product_name) LIKE ? OR LOWER(product_code) LIKE ?) LIMIT 4')
      .all(orgId, `%${q}%`, `%${q}%`)
      .map((r: any) => ({ ...r, type: 'product', path: `/products` }));

    const tpls = db
      .prepare('SELECT id, name AS title, document_type AS subtitle FROM templates WHERE organization_id = ? AND is_archived = 0 AND LOWER(name) LIKE ? LIMIT 4')
      .all(orgId, `%${q}%`)
      .map((r: any) => ({ ...r, type: 'template', path: `/templates/${r.id}/design` }));

    res.json({ results: [...invs, ...custs, ...prods, ...tpls] });
  });

  return router;
}
