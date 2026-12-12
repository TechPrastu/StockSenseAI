const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

export function apiPath(path, params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value));
    }
  });
  const query = search.toString();
  return `${API_BASE_URL}${path}${query ? `?${query}` : ''}`;
}

export async function getJson(path, { params, signal, cache = 'no-store' } = {}) {
  const response = await fetch(apiPath(path, params), {
    headers: { Accept: 'application/json' },
    cache,
    signal,
  });

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The server returned an invalid response (${response.status}).`);
  }

  if (!response.ok || payload?.error) {
    throw new Error(payload?.error || `Request failed (${response.status}).`);
  }

  return payload;
}

export async function sendJson(path, { method = 'POST', body, csrfToken, signal } = {}) {
  const headers = { Accept: 'application/json', 'Content-Type': 'application/json' };
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken;

  const response = await fetch(apiPath(path), {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });

  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The server returned an invalid response (${response.status}).`);
  }

  if (!response.ok || payload?.error) {
    throw new Error(payload?.error || `Request failed (${response.status}).`);
  }

  return payload;
}

export function finiteNumber(value) {
  if (value === null || value === undefined || value === '') return null;
  const number = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(number) ? number : null;
}

export function formatPrice(value, decimals = 2) {
  const number = finiteNumber(value);
  return number === null
    ? 'N/A'
    : `₹${number.toLocaleString('en-IN', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
      })}`;
}

export function formatPercent(value, decimals = 2, includeSign = false) {
  const number = finiteNumber(value);
  if (number === null) return 'N/A';
  const sign = includeSign && number > 0 ? '+' : '';
  return `${sign}${number.toFixed(decimals)}%`;
}

export function formatTimestamp(value) {
  return value && value !== '--' ? value : 'Awaiting update';
}
