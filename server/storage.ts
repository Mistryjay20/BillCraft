import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export interface StorageDriver {
  readonly driverName: 'local' | 's3';
  saveFile(key: string, buffer: Buffer, contentType: string): Promise<{ storageKey: string; sizeBytes: number }>;
  readFile(key: string): Promise<Buffer | null>;
  exists(key: string): Promise<boolean>;
  deleteFile(key: string): Promise<boolean>;
}

export interface StorageConfigEnv {
  STORAGE_DRIVER?: string;
  LOCAL_STORAGE_DIR?: string;
  S3_BUCKET?: string;
  S3_REGION?: string;
  S3_ENDPOINT_URL?: string;
  S3_ACCESS_KEY_ID?: string;
  S3_SECRET_ACCESS_KEY?: string;
}

export class LocalStorageDriver implements StorageDriver {
  readonly driverName = 'local' as const;
  readonly baseDir: string;

  constructor(baseDir = './storage') {
    const resolved = path.resolve(process.cwd(), baseDir.trim() || './storage');
    this.baseDir = resolved;
    fs.mkdirSync(this.baseDir, { recursive: true });
  }

  private resolveSafe(key: string): string {
    const cleaned = key.replace(/^\/+/, '');
    const full = path.resolve(this.baseDir, cleaned);
    const rel = path.relative(this.baseDir, full);
    if (rel === '' || rel.startsWith('..') || path.isAbsolute(rel)) {
      throw new Error('Invalid storage key path');
    }
    return full;
  }

  async saveFile(key: string, buffer: Buffer): Promise<{ storageKey: string; sizeBytes: number }> {
    const full = this.resolveSafe(key);
    fs.mkdirSync(path.dirname(full), { recursive: true });
    fs.writeFileSync(full, buffer);
    return { storageKey: key, sizeBytes: buffer.byteLength };
  }

  async readFile(key: string): Promise<Buffer | null> {
    const full = this.resolveSafe(key);
    if (!fs.existsSync(full)) return null;
    const stat = fs.statSync(full);
    return stat.isFile() ? fs.readFileSync(full) : null;
  }

  async exists(key: string): Promise<boolean> {
    const full = this.resolveSafe(key);
    return fs.existsSync(full) && fs.statSync(full).isFile();
  }

  async deleteFile(key: string): Promise<boolean> {
    const full = this.resolveSafe(key);
    if (!fs.existsSync(full)) return false;
    fs.unlinkSync(full);
    return true;
  }
}

export interface S3DriverOptions {
  bucket: string;
  region?: string;
  endpointUrl?: string;
  accessKeyId?: string;
  secretAccessKey?: string;
}

function sha256Hex(data: Buffer | string): string {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function hmacSha256(key: Buffer | string, data: string): Buffer {
  return crypto.createHmac('sha256', key).update(data).digest();
}

function encodeS3Path(key: string): string {
  return key
    .replace(/^\/+/, '')
    .split('/')
    .map((seg) => encodeURIComponent(seg))
    .join('/');
}

/**
 * S3-compatible object storage driver supporting AWS S3 and Cloudflare R2
 * via AWS Signature Version 4. Only instantiated when STORAGE_DRIVER=s3.
 */
export class S3CompatibleStorageDriver implements StorageDriver {
  readonly driverName = 's3' as const;
  readonly bucket: string;
  readonly region: string;
  readonly endpointUrl: string;
  private readonly accessKeyId: string;
  private readonly secretAccessKey: string;

  constructor(options: S3DriverOptions) {
    if (!options.bucket || !options.bucket.trim()) {
      throw new Error('S3_BUCKET is required when STORAGE_DRIVER=s3.');
    }
    if (!options.accessKeyId?.trim() || !options.secretAccessKey?.trim()) {
      throw new Error('S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required when STORAGE_DRIVER=s3.');
    }
    this.bucket = options.bucket.trim();
    this.region = options.region?.trim() || 'auto';
    const rawEndpoint = options.endpointUrl?.trim();
    this.endpointUrl = rawEndpoint
      ? rawEndpoint.replace(/\/+$/, '')
      : `https://s3.${this.region === 'auto' ? 'us-east-1' : this.region}.amazonaws.com`;
    this.accessKeyId = options.accessKeyId.trim();
    this.secretAccessKey = options.secretAccessKey.trim();
  }

  private buildRequest(method: 'GET' | 'PUT' | 'HEAD' | 'DELETE', key: string, body?: Buffer, contentType?: string) {
    const encodedKey = encodeS3Path(key);
    const targetUrl = new URL(`${this.endpointUrl}/${encodeURIComponent(this.bucket)}/${encodedKey}`);

    const now = new Date();
    const amzDate = now.toISOString().replace(/[:-]|\.\d{3}/g, '');
    const dateStamp = amzDate.slice(0, 8);
    const payloadHash = sha256Hex(body ?? '');

    const headers: Record<string, string> = {
      host: targetUrl.host,
      'x-amz-date': amzDate,
      'x-amz-content-sha256': payloadHash,
    };
    if (contentType) {
      headers['content-type'] = contentType;
    }

    if (this.accessKeyId && this.secretAccessKey) {
      const sortedHeaderKeys = Object.keys(headers).sort();
      const canonicalHeaders = sortedHeaderKeys.map((k) => `${k}:${headers[k]}\n`).join('');
      const signedHeaders = sortedHeaderKeys.join(';');

      const canonicalRequest = [
        method,
        targetUrl.pathname,
        '',
        canonicalHeaders,
        signedHeaders,
        payloadHash,
      ].join('\n');

      const credentialScope = `${dateStamp}/${this.region}/s3/aws4_request`;
      const stringToSign = [
        'AWS4-HMAC-SHA256',
        amzDate,
        credentialScope,
        sha256Hex(canonicalRequest),
      ].join('\n');

      const kDate = hmacSha256(`AWS4${this.secretAccessKey}`, dateStamp);
      const kRegion = hmacSha256(kDate, this.region);
      const kService = hmacSha256(kRegion, 's3');
      const kSigning = hmacSha256(kService, 'aws4_request');
      const signature = crypto.createHmac('sha256', kSigning).update(stringToSign).digest('hex');

      headers.authorization =
        `AWS4-HMAC-SHA256 Credential=${this.accessKeyId}/${credentialScope}, ` +
        `SignedHeaders=${signedHeaders}, Signature=${signature}`;
    }

    return { url: targetUrl.toString(), headers };
  }

  async saveFile(key: string, buffer: Buffer, contentType = 'application/pdf'): Promise<{ storageKey: string; sizeBytes: number }> {
    const req = this.buildRequest('PUT', key, buffer, contentType);
    const res = await fetch(req.url, {
      method: 'PUT',
      headers: req.headers,
      body: new Uint8Array(buffer),
    });
    if (!res.ok) {
      throw new Error(`S3 PutObject failed (${res.status}): ${await res.text()}`);
    }
    return { storageKey: key, sizeBytes: buffer.byteLength };
  }

  async readFile(key: string): Promise<Buffer | null> {
    const req = this.buildRequest('GET', key);
    const res = await fetch(req.url, { method: 'GET', headers: req.headers });
    if (res.status === 404) return null;
    if (!res.ok) {
      throw new Error(`S3 GetObject failed (${res.status}): ${await res.text()}`);
    }
    return Buffer.from(await res.arrayBuffer());
  }

  async exists(key: string): Promise<boolean> {
    const req = this.buildRequest('HEAD', key);
    const res = await fetch(req.url, { method: 'HEAD', headers: req.headers });
    if (res.status === 404) return false;
    if (!res.ok) {
      throw new Error(`S3 HeadObject failed (${res.status})`);
    }
    return true;
  }

  async deleteFile(key: string): Promise<boolean> {
    const req = this.buildRequest('DELETE', key);
    const res = await fetch(req.url, { method: 'DELETE', headers: req.headers });
    if (res.status === 404) return false;
    if (!res.ok && res.status !== 204) {
      throw new Error(`S3 DeleteObject failed (${res.status})`);
    }
    return true;
  }
}

export function createStorageDriver(env: StorageConfigEnv = process.env): StorageDriver {
  const driver = (env.STORAGE_DRIVER || 'local').trim().toLowerCase();

  if (driver === 'local') {
    // Exclusively uses LOCAL_STORAGE_DIR; ignores all S3_* variables and never connects to localhost:9000
    return new LocalStorageDriver(env.LOCAL_STORAGE_DIR || './storage');
  }

  if (driver === 's3') {
    if (!env.S3_BUCKET || !env.S3_BUCKET.trim()) {
      throw new Error('S3_BUCKET is required when STORAGE_DRIVER=s3.');
    }
    if (!env.S3_ACCESS_KEY_ID?.trim() || !env.S3_SECRET_ACCESS_KEY?.trim()) {
      throw new Error('S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY are required when STORAGE_DRIVER=s3.');
    }
    return new S3CompatibleStorageDriver({
      bucket: env.S3_BUCKET,
      region: env.S3_REGION,
      endpointUrl: env.S3_ENDPOINT_URL,
      accessKeyId: env.S3_ACCESS_KEY_ID,
      secretAccessKey: env.S3_SECRET_ACCESS_KEY,
    });
  }

  throw new Error(`Unsupported STORAGE_DRIVER: "${env.STORAGE_DRIVER}". Must be "local" or "s3".`);
}
