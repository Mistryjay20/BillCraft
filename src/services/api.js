import { useAuthStore } from '../stores/useAuthStore.js';
import { API_BASE_URL } from '../config/runtime.js';

const REQUEST_TIMEOUT_MS = 45000;

function createTimeoutSignal(existingSignal) {
  if (existingSignal) return existingSignal;
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function') {
    return AbortSignal.timeout(REQUEST_TIMEOUT_MS);
  }
  return undefined;
}

async function fetchWithErrorHandling(url, fetchOptions) {
  try {
    return await fetch(url, {
      ...fetchOptions,
      signal: createTimeoutSignal(fetchOptions.signal),
    });
  } catch (err) {
    if (err?.name === 'TimeoutError' || err?.name === 'AbortError') {
      const timeoutErr = new Error('Request timed out. Please check your network connection and try again.');
      timeoutErr.status = 504;
      throw timeoutErr;
    }
    const netErr = new Error('Unable to reach BillCraft server. Verify your connection and API URL.');
    netErr.status = 0;
    throw netErr;
  }
}

export async function triggerBlobDownload(blob, fileNameHint = 'download.pdf') {
  const safeName = String(fileNameHint || 'download.pdf').replace(/[\\/:*?"<>|]/g, '_');
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = safeName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
  return null;
}

async function refreshAccessToken() {
  const state = useAuthStore.getState();
  if (!state.refreshToken) return null;
  try {
    const res = await fetchWithErrorHandling(`${API_BASE_URL}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken: state.refreshToken }),
    });
    if (!res.ok) {
      state.logout();
      return null;
    }
    const data = await res.json();
    state.setTokens(data.accessToken, data.refreshToken);
    return data.accessToken;
  } catch {
    state.logout();
    return null;
  }
}

export async function apiRequest(path, options = {}) {
  const state = useAuthStore.getState();
  const headers = {
    ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
    ...(state.accessToken ? { Authorization: `Bearer ${state.accessToken}` } : {}),
    ...(state.activeOrgId ? { 'X-Organization-Id': state.activeOrgId } : {}),
    ...(options.headers || {}),
  };

  const res = await fetchWithErrorHandling(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body: options.body && typeof options.body !== 'string' && !(options.body instanceof FormData)
      ? JSON.stringify(options.body)
      : options.body,
  });

  if (res.status === 401 && !options._retried && state.refreshToken) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return apiRequest(path, { ...options, _retried: true });
    }
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      message = errData.detail || errData.message || message;
    } catch {
      // ignore non-json
    }
    const error = new Error(message);
    error.status = res.status;
    throw error;
  }

  if (options.responseType === 'blob') {
    return res.blob();
  }
  return res.json();
}

export async function fetchAuthorizedFileBlob(urlOrPath, options = {}) {
  const state = useAuthStore.getState();
  const str = String(urlOrPath || '');
  const targetUrl = str.startsWith('http://') || str.startsWith('https://')
    ? str
    : str.startsWith('/api/v1/')
      ? `${API_BASE_URL}${str.slice('/api/v1'.length)}`
      : str.startsWith('/')
        ? `${API_BASE_URL}${str}`
        : `${API_BASE_URL}/${str}`;

  const res = await fetchWithErrorHandling(targetUrl, {
    headers: {
      ...(state.accessToken ? { Authorization: `Bearer ${state.accessToken}` } : {}),
      ...(state.activeOrgId ? { 'X-Organization-Id': state.activeOrgId } : {}),
    },
  });

  if (res.status === 401 && !options._retried && state.refreshToken) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return fetchAuthorizedFileBlob(urlOrPath, { _retried: true });
    }
  }
  if (!res.ok) {
    throw new Error(`Failed to fetch protected file (${res.status})`);
  }
  return res.blob();
}

export async function uploadFormFile(file, purpose = 'form_upload') {
  const formData = new FormData();
  formData.append('file', file);
  return apiRequest(`/files/upload?purpose=${encodeURIComponent(purpose)}`, {
    method: 'POST',
    body: formData,
  });
}

export async function uploadSignatureDataUrl(dataUrl, fileName = 'signature.png') {
  return apiRequest('/files/signature', {
    method: 'POST',
    body: { dataUrl, fileName },
  });
}

export async function downloadDocumentPdf(documentId, kind, fileNameHint, copy = 'original') {
  const params = new URLSearchParams();
  if (kind) params.set('kind', kind);
  if (copy === 'duplicate') params.set('copy', 'duplicate');
  const query = params.toString();
  const blob = await apiRequest(`/documents/${documentId}/download${query ? `?${query}` : ''}`, {
    responseType: 'blob',
  });
  await triggerBlobDownload(blob, fileNameHint || `document-${documentId}.pdf`);
}

export async function publicApiRequest(path, options = {}) {
  const headers = {
    ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {}),
  };

  const res = await fetchWithErrorHandling(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body: options.body && typeof options.body !== 'string' && !(options.body instanceof FormData)
      ? JSON.stringify(options.body)
      : options.body,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      message = errData.detail || errData.message || message;
    } catch {
      // ignore non-json
    }
    const error = new Error(message);
    error.status = res.status;
    throw error;
  }

  if (options.responseType === 'blob') {
    return res.blob();
  }
  return res.json();
}

export async function downloadPublicQuotationPdf(token, fileNameHint) {
  const blob = await publicApiRequest(`/public/quotations/${encodeURIComponent(token)}/pdf`, {
    responseType: 'blob',
  });
  await triggerBlobDownload(blob, fileNameHint || 'quotation.pdf');
}

export async function fetchReportExport(params = {}) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      searchParams.set(k, String(v));
    }
  });
  return apiRequest(`/reports/export?${searchParams.toString()}`, {
    responseType: 'blob',
  });
}

export async function downloadReportExport(params = {}, fileNameHint) {
  const blob = await fetchReportExport(params);
  const fmt = (params.format || 'csv').toLowerCase();
  const ext = fmt === 'xlsx' ? 'xlsx' : fmt === 'pdf' ? 'pdf' : 'csv';
  await triggerBlobDownload(blob, fileNameHint || `billcraft-${params.reportType || 'report'}.${ext}`);
}
