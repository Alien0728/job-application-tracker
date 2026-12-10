import { today } from './dates';
import { resumeLabel, type T } from './i18n';
import { MODE_NAME, modeOf, monthsOf, TYPE_NAME, typeOf, viewsOf } from './records';
import { byUpdated } from './sort';
import { STAGE_KEYS, type Application } from './types';

export const stageName = (t: T, k: string): string => ((STAGE_KEYS as readonly string[]).includes(k) ? t('st.' + k) : k);

// 卡片 / 列表上显示的文字：Full-time，Contract · 6 个月（English：Contract · 6 months）
export function typeText(t: T, a: Application): string {
  const m = monthsOf(a);
  const name = TYPE_NAME[typeOf(a)];
  return m ? `${name} · ${t('months.text', { n: m })}` : name;
}

function saveFile(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const CSV_COLS: readonly [string, string][] = [
  ['company', 'f.company'], ['role', 'f.role'], ['status', 'fs.status'], ['location', 'f.location'], ['workMode', 'f.workMode'],
  ['jobType', 'f.jobType'], ['contractMonths', 'f.contractMonths'], ['channel', 'f.channel'], ['salary', 'csv.salary'],
  ['appliedAt', 'f.appliedAt'], ['views', 'csv.views'], ['resume', 'csv.resume'], ['contact', 'f.contact'],
  ['nextStep', 'csv.nextStep'], ['nextDate', 'csv.nextDate'], ['url', 'csv.url'], ['notes', 'f.notes'],
];
// 以 = + - @ 开头的单元格 Excel 会当公式执行，前面加 ' 当成纯文本
const FORMULA_RE = /^[=+\-@\t\r]/;
const QUOTE_RE = /[",\n\r]/;
function esc(v: unknown): string {
  let s = String(v ?? '');
  if (FORMULA_RE.test(s)) s = "'" + s;
  return QUOTE_RE.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function cell(t: T, a: Application, k: string): unknown {
  switch (k) {
    case 'status': return stageName(t, a.status);
    case 'resume': return resumeLabel(t, a.resume);
    case 'workMode': return MODE_NAME[modeOf(a)];
    case 'jobType': return TYPE_NAME[typeOf(a)];
    case 'contractMonths': return monthsOf(a);
    case 'views': return viewsOf(a).length;
    default: return (a as unknown as Record<string, unknown>)[k];
  }
}
export function exportCsv(t: T, apps: readonly Application[]) {
  const lines = [CSV_COLS.map(([, key]) => esc(t(key))).join(',')]
    .concat(apps.toSorted(byUpdated).map(a => CSV_COLS.map(([k]) => esc(cell(t, a, k))).join(',')));
  saveFile(t('file.csv', { d: today() }), '﻿' + lines.join('\r\n'), 'text/csv;charset=utf-8');
}
export function exportBackup(t: T, apps: readonly Application[]) {
  const body = { app: 'job-tracker', version: 1, exportedAt: new Date().toISOString(), applications: apps };
  saveFile(t('file.backup', { d: today() }), JSON.stringify(body, null, 2), 'application/json');
}
