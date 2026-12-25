import crypto from 'node:crypto';
import jwt from 'jsonwebtoken';
import { Request, Response, NextFunction } from 'express';
import { db, newId, nowIso } from './db.js';

const JWT_SECRET = process.env.JWT_SECRET || 'billcraft-dev-jwt-secret-change-in-prod';
const JWT_REFRESH_SECRET = process.env.JWT_REFRESH_SECRET || 'billcraft-dev-refresh-secret-change-in-prod';

export type OrgRole = 'Owner' | 'Admin' | 'Staff' | 'Viewer';

export interface AuthedRequest extends Request {
  user?: {
    id: string;
    email: string;
    fullName: string;
  };
  orgId?: string;
  orgRole?: OrgRole;
}

export function hashToken(token: string): string {
  return crypto.createHash('sha256').update(token).digest('hex');
}

export function issueTokenPair(user: { id: string; email: string; fullName: string }) {
  const accessToken = jwt.sign(
    { sub: user.id, email: user.email, name: user.fullName, type: 'access' },
    JWT_SECRET,
    { expiresIn: '2h' }
  );
  const refreshToken = jwt.sign(
    { sub: user.id, jti: newId(), type: 'refresh' },
    JWT_REFRESH_SECRET,
    { expiresIn: '14d' }
  );
  const expiresAt = new Date(Date.now() + 14 * 24 * 60 * 60 * 1000).toISOString();
  db.prepare(
    'INSERT INTO refresh_tokens (id, user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?, ?)'
  ).run(newId(), user.id, hashToken(refreshToken), expiresAt, nowIso());

  return { accessToken, refreshToken };
}

export function verifyRefreshToken(token: string): { sub: string } | null {
  try {
    const decoded = jwt.verify(token, JWT_REFRESH_SECRET) as any;
    if (decoded?.type !== 'refresh' || !decoded.sub) return null;
    const row = db
      .prepare('SELECT id, revoked_at, expires_at FROM refresh_tokens WHERE token_hash = ?')
      .get(hashToken(token)) as any;
    if (!row || row.revoked_at || new Date(row.expires_at).getTime() < Date.now()) {
      return null;
    }
    return { sub: decoded.sub };
  } catch {
    return null;
  }
}

export function revokeRefreshToken(token: string) {
  db.prepare('UPDATE refresh_tokens SET revoked_at = ? WHERE token_hash = ?').run(nowIso(), hashToken(token));
}

export function requireAuth(req: AuthedRequest, res: Response, next: NextFunction) {
  const authHeader = req.headers.authorization || '';
  const queryToken = typeof req.query.token === 'string' ? req.query.token : '';
  const bearer = authHeader.startsWith('Bearer ') ? authHeader.slice(7).trim() : queryToken;

  if (!bearer) {
    return res.status(401).json({ detail: 'Authentication credentials were not provided.' });
  }

  try {
    const payload = jwt.verify(bearer, JWT_SECRET) as any;
    if (payload.type !== 'access' || !payload.sub) {
      return res.status(401).json({ detail: 'Invalid access token.' });
    }
    const user = db.prepare('SELECT id, email, full_name, is_active FROM users WHERE id = ?').get(payload.sub) as any;
    if (!user || !user.is_active) {
      return res.status(401).json({ detail: 'User account is inactive or not found.' });
    }
    req.user = { id: user.id, email: user.email, fullName: user.full_name };
    next();
  } catch {
    return res.status(401).json({ detail: 'Token expired or invalid.' });
  }
}

/**
 * Verifies user membership in the requested organization.
 * Never trusts client-supplied X-Organization-Id without checking organization_users.
 */
export function requireOrgMembership(allowedRoles?: OrgRole[]) {
  return (req: AuthedRequest, res: Response, next: NextFunction) => {
    if (!req.user) {
      return res.status(401).json({ detail: 'Unauthorized' });
    }
    const requestedOrgId = String(req.headers['x-organization-id'] || req.query.organizationId || '').trim();
    let membership: any;

    if (requestedOrgId) {
      membership = db
        .prepare('SELECT organization_id, role FROM organization_users WHERE organization_id = ? AND user_id = ?')
        .get(requestedOrgId, req.user.id);
      if (!membership) {
        return res.status(403).json({ detail: 'Forbidden: You are not a member of this organization.' });
      }
    } else {
      membership = db
        .prepare('SELECT organization_id, role FROM organization_users WHERE user_id = ? ORDER BY created_at ASC LIMIT 1')
        .get(req.user.id);
      if (!membership) {
        return res.status(403).json({ detail: 'No organization membership found for user.' });
      }
    }

    if (allowedRoles && !allowedRoles.includes(membership.role as OrgRole)) {
      return res.status(403).json({
        detail: `Forbidden: Role "${membership.role}" does not have permission for this action.`,
      });
    }

    req.orgId = membership.organization_id;
    req.orgRole = membership.role as OrgRole;
    next();
  };
}

export function writeAuditLog(
  orgId: string,
  userId: string | undefined,
  action: string,
  entityType: string,
  entityId: string,
  metadata: Record<string, any> = {}
) {
  db.prepare(
    'INSERT INTO audit_logs (id, organization_id, user_id, action, entity_type, entity_id, metadata_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)'
  ).run(newId(), orgId, userId || null, action, entityType, entityId, JSON.stringify(metadata), nowIso());
}
