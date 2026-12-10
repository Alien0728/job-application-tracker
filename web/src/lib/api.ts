import type { Lang } from './i18n';
import type { Application } from './types';

// 出错时抛出的对象：msg 是服务器按页面语言给的提示；offline = 连不上本地服务
export class ApiError extends Error {
  readonly status: number;
  readonly data: { error?: string; code?: string; current?: Application | null } | null;
  readonly offline: boolean;
  constructor(msg: string, status = 0, data: ApiError['data'] = null, offline = false) {
    super(msg);
    this.status = status;
    this.data = data;
    this.offline = offline;
  }
}
// 页面自己产生的提示（不是服务器回的）
export class UserError extends Error {}

export async function api<R>(lang: Lang, method: string, path: string, body?: unknown, httpError?: (s: number) => string): Promise<R> {
  let r: Response;
  try {
    r = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-Job-Tracker': '1', 'X-Job-Tracker-Lang': lang },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError('', 0, null, true);
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError((data && data.error) || (httpError ? httpError(r.status) : String(r.status)), r.status, data);
  return data as R;
}

export interface ImportResult {
  added: number;
  updated: number;
  unchanged: number;
  skipped: number;
}
