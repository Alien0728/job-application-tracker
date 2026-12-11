import { isDay, sortDays, today } from './dates';
import {
  DEFAULT_MODE, DEFAULT_TYPE, FIELDS, FORM_KEYS, JOB_TYPES, MODES,
  type Application, type Field, type FormKey, type FormValues, type JobInfo, type JobInfoField, type JobType, type Status, type WorkMode,
} from './types';

export const MODE_NAME: Record<WorkMode, string> = Object.fromEntries(MODES.map(m => [m.k, m.n])) as Record<WorkMode, string>;
export const TYPE_NAME: Record<JobType, string> = Object.fromEntries(JOB_TYPES.map(t => [t.k, t.n])) as Record<JobType, string>;

export const modeOf = (a: Partial<Application> | null | undefined): WorkMode =>
  a && a.workMode && a.workMode in MODE_NAME ? a.workMode : DEFAULT_MODE;
export const typeOf = (a: Partial<Application> | null | undefined): JobType =>
  a && a.jobType && a.jobType in TYPE_NAME ? a.jobType : DEFAULT_TYPE;
export const monthsOf = (a: Partial<Application>): number | null =>
  typeOf(a) === 'contract' && Number(a.contractMonths) > 0 ? Number(a.contractMonths) : null;
export const viewsOf = (a: Partial<Application> | null | undefined): string[] =>
  a && Array.isArray(a.views) ? a.views : [];

export const lastChange = (a: Application): string | null =>
  (a.history && a.history.length ? a.history[a.history.length - 1].at : null) || a.appliedAt || a.createdAt || null;
export const reached = (a: Application, keys: readonly Status[]): boolean =>
  keys.includes(a.status) || (a.history || []).some(x => keys.includes(x.status));
// 已结束：未通过、招聘已关闭、已放弃（看板上归到同一列）
export const ENDED: readonly Status[] = ['rejected', 'filled', 'closed'];
export const isOpen = (a: Application): boolean => !ENDED.includes(a.status);
// 「已投递 / Review」：等对方回音的状态（久无回音提醒、+1 查看按钮）
export const HAS_APPLIED: readonly Status[] = ['applied', 'review'];
// 已投递 / Review 多少天没动静就提醒；也用于「多久没备份」
export const STALE_DAYS = 14;
export function lastActivity(a: Application): string | null {
  const v = viewsOf(a);
  const l = lastChange(a);
  return v.length && (!l || v[v.length - 1] > String(l).slice(0, 10)) ? v[v.length - 1] : l;
}

// 地点归到城市：「Boon Lay, West Region, Singapore」「勿洛站 EW5」都算新加坡。名字是存下来的 key，显示时再翻译
const REGIONS: readonly [string, RegExp][] = [
  ['新加坡', /singapore|新加坡|\bsg\b|\b(EW|NS|NE|CC|DT|TE|CE|CG)\d{1,2}\b/i],
  ['新山', /johor|\bjb\b|新山|柔佛/i],
  ['吉隆坡', /kuala\s*lumpur|\bkl\b|吉隆坡|selangor|雪兰莪|petaling|\bpj\b/i],
  ['槟城', /penang|槟城/i],
  ['远程', /remote|远程|\bwfh\b/i],
];
export function regionOf(loc: string): string {
  const s = String(loc || '').trim();
  if (!s) return '';
  for (const [name, re] of REGIONS) if (re.test(s)) return name;
  return s.split(/[,，]/).pop()!.trim();
}
const REMOTE_RE = /remote|远程|\bwfh\b/i;
const HYBRID_RE = /hybrid|混合/i;
export const guessMode = (loc: string): WorkMode | null => (REMOTE_RE.test(loc) ? 'remote' : HYBRID_RE.test(loc) ? 'hybrid' : null);

// ---------- 状态与投递日期 ----------
// 「想投」还没投，「已放弃」可能没投就放弃了，「招聘已关闭」可能没来得及投就关了；
// 其他状态都说明已经投出去，应该有投递日期。投递日期一旦有了，切到任何状态都不清空、不改写。
export const NOT_SENT: readonly Status[] = ['wish', 'filled', 'closed'];
// 投出去了吗：有投递日期，或者状态说明已经投了
export const wasSent = (a: Pick<Application, 'status' | 'appliedAt'>): boolean =>
  a.status !== 'wish' && (!NOT_SENT.includes(a.status) || isDay(a.appliedAt));
export const NEW_STAGES: readonly Status[] = ['wish', 'applied'];   // 新增投递只能从这两个状态开始
const lastDay = (a: Pick<Application, 'history'>): string => {
  const h = a.history || [];
  return h.length ? String(h[h.length - 1].at).slice(0, 10) : '';
};
export type StatusPatch = Pick<Application, 'status' | 'history'> & { appliedAt?: string };
// 把状态改成 status 时要一起改的内容：补投递日期（只补空的）+ 追加一条状态记录
export function statusPatch(a: Pick<Application, 'history' | 'appliedAt'>, status: Status): StatusPatch {
  const patch: StatusPatch = { status, history: [] };
  if (!NOT_SENT.includes(status) && !isDay(a.appliedAt)) patch.appliedAt = today();
  const appliedAt = patch.appliedAt || a.appliedAt;
  // 第一次「已投递」记在投递日期那天（补录以前投的也对得上），其余记今天
  const first = status === 'applied' && !(a.history || []).some(x => x.status === 'applied');
  const at = first && isDay(appliedAt) && appliedAt <= today() && appliedAt >= lastDay(a) ? appliedAt : today();
  patch.history = [...(a.history || []), { status, at }];
  return patch;
}

// ---------- 保存编辑：只提交改过的字段，和别的标签页的修改合并 ----------
type Comparable = Partial<Record<FormKey | 'views', unknown>>;
export const differs = (k: FormKey | 'views', x: unknown, y: unknown): boolean =>
  k === 'views'
    ? sortDays((x as string[]) || []).join() !== sortDays((y as string[]) || []).join()
    : String(x ?? '') !== String(y ?? '');
// 这个字段我改过吗？把投递日期清空不算修改（投递日期不会被清空）
export const edited = (k: FormKey, mine: Comparable, base: Comparable): boolean =>
  !(k === 'appliedAt' && !mine.appliedAt) && differs(k, mine[k], base[k]);
// 查看日期按「次」合并：我加的加上，我删的删掉，别人加的保留
export function mergeViews(baseV: readonly string[], mineV: readonly string[], curV: readonly string[]): string[] {
  const out = [...(curV || [])];
  const left = [...(mineV || [])];
  for (const d of baseV || []) {
    const i = left.indexOf(d);
    if (i >= 0) left.splice(i, 1);
    else {
      const j = out.indexOf(d);
      if (j >= 0) out.splice(j, 1);
    }
  }
  return sortDays([...out, ...left]);
}
export function applyEdits(cur: Application, mine: FormValues, base: Application): Application {
  const rec: Record<string, unknown> = { ...cur };
  for (const k of FORM_KEYS) if (edited(k, mine, base)) rec[k] = mine[k];
  rec.views = differs('views', mine.views, base.views) ? mergeViews(base.views, mine.views, viewsOf(cur)) : viewsOf(cur);
  const out = rec as unknown as Application;
  if (out.status !== cur.status) Object.assign(out, statusPatch({ ...cur, appliedAt: out.appliedAt }, out.status));
  if (!NOT_SENT.includes(out.status) && !isDay(out.appliedAt)) out.appliedAt = today();
  return out;
}
// 两边都改了同一个字段、改成的值又不一样
export const clashes = (mine: FormValues, base: Application, now: Application): FormKey[] =>
  FORM_KEYS.filter(k => edited(k, mine, base) && differs(k, now[k], base[k]) && differs(k, now[k], mine[k]));

// 记录 → 表单里的文字（数字等都转成字符串）
export const fieldsOf = (a: Partial<Application> | null): Record<(typeof FIELDS)[number], string> =>
  Object.fromEntries(FIELDS.map(f => [f, a && a[f] != null ? String(a[f]) : ''])) as Record<(typeof FIELDS)[number], string>;

// 职位链接读出来的内容填进表单：只填空着的格子，不改用户已经填的
export const JOB_INFO_FIELDS: readonly JobInfoField[] = ['company', 'role', 'location', 'salary', 'channel'];
export function fillFromJob<V extends Record<Field, string>>(values: V, info: JobInfo['fields']): { values: V; filled: JobInfoField[] } {
  const filled = JOB_INFO_FIELDS.filter(f => info[f] && !values[f].trim());
  return { values: filled.length ? { ...values, ...Object.fromEntries(filled.map(f => [f, info[f]])) } : values, filled };
}

export const newId = (): string => 'a' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
