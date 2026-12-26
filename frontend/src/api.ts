export type Session = { id: number; username: string; role: 'admin' | 'user'; mustChange: boolean; csrfToken: string; remainingMs: number };

export class ApiError extends Error {
  fields: Record<string, string>;

  constructor(public status: number, detail: string | { message?: string; fields?: Record<string, string> }) {
    super(typeof detail === 'string' ? detail : detail.message ?? '请求失败，请检查字段。');
    this.fields = typeof detail === 'string' ? {} : detail.fields ?? {};
  }
}

export async function request(path: string, options: RequestInit = {}) {
  const response = await fetch(path, { ...options, credentials: 'same-origin' });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail === 'Not Found' ? '服务接口暂不可用，请稍后重试。' : body?.detail;
    throw new ApiError(response.status, detail ?? '请求失败，请稍后重试。');
  }
  return response;
}

export function post(path: string, body: unknown, csrf?: string, method = 'POST') {
  return request(path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(csrf && { 'X-CSRF-Token': csrf }) },
    body: JSON.stringify(body),
  });
}

export async function downloadResponse(response: Response, fallback: string) {
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  const plain = /filename="([^"]+)"/i.exec(disposition)?.[1];
  const filename = encoded ? decodeURIComponent(encoded) : plain ?? fallback;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.hidden = true;
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }
}
