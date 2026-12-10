// 日期都用 YYYY-MM-DD 字符串（本地时区）；createdAt / updatedAt 是 UTC 的 ISO 时间
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;

export const today = (): string => new Date().toLocaleDateString('sv');
export const isDay = (s: unknown): s is string => typeof s === 'string' && DAY_RE.test(s);
export const parseDay = (s: string): Date => {
  const [y, m, d] = String(s).split('-').map(Number);
  return new Date(y, m - 1, d);
};
export const daysSince = (s: string | null | undefined): number | null =>
  s ? Math.floor((parseDay(today()).getTime() - parseDay(String(s).slice(0, 10)).getTime()) / 864e5) : null;
// 卡片上的短日期：中文 3/14，English 14/3
export function fmtMD(lang: string, s: string): string {
  const d = parseDay(s);
  return lang === 'en' ? `${d.getDate()}/${d.getMonth() + 1}` : `${d.getMonth() + 1}/${d.getDate()}`;
}
export const fmtWeek = (locale: string, s: string): string => parseDay(s).toLocaleDateString(locale, { weekday: 'short' });
export const sortDays = (list: readonly string[]): string[] => [...list].sort();

// 创建时间显示成本地日期；导入的怪格式就取前 10 个字符
export function createdDay(createdAt: string): string {
  const d = new Date(createdAt || '');
  return Number.isNaN(d.getTime()) ? String(createdAt || '').slice(0, 10) : d.toLocaleDateString('sv');
}
export function createdTitle(createdAt: string, locale: string): string | undefined {
  const d = new Date(createdAt || '');
  return Number.isNaN(d.getTime()) ? undefined : d.toLocaleString(locale, { hour12: false });
}
