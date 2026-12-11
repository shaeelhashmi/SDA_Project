const BASE = '';

export function getToken(): string | null {
  return localStorage.getItem('uems_token');
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem('uems_token', token);
  else localStorage.removeItem('uems_token');
}

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(`${BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (Array.isArray(err.detail)) {
        detail = err.detail
          .map((item: any) => String(item?.msg || JSON.stringify(item)).replace(/^Value error,\s*/i, ''))
          .join('; ');
      } else if (err.detail) {
        detail = err.detail;
      }
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return res.json();
  }
  return res as unknown as T;
}
