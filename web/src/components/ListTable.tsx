import type { ReactNode } from 'react';
import { createdDay, createdTitle, daysSince, isDay } from '../lib/dates';
import { stageName, typeText } from '../lib/display';
import type { T } from '../lib/i18n';
import { lastChange, MODE_NAME, modeOf, monthsOf, typeOf, viewsOf } from '../lib/records';
import { sortRows, type SortState, type SortValue } from '../lib/sort';
import { DEFAULT_TYPE, MAX_MONTHS, MODES, STAGE_KEYS, type Application } from '../lib/types';
import { useLang } from '../state/lang';
import { activate } from './activate';

const STAGE_ORDER = new Map<string, number>(STAGE_KEYS.map((k, i) => [k, i]));
const MODE_ORDER = new Map<string, number>(MODES.map((m, i) => [m.k, i]));
const txt = (v: unknown): string | null => String(v || '').trim() || null;

interface Ctx { t: T; locale: string }
interface TableCol {
  k: string;
  t: string;   // 表头的翻译 key
  v: (a: Application) => SortValue;
  td: (a: Application, c: Ctx) => ReactNode;
}
// 列表视图的列。点表头排序：第一次升序、第二次降序、第三次恢复默认（最新创建在前）。空值总排在最后。
export const TABLE_COLS: readonly TableCol[] = [
  { k: 'company', t: 'th.company', v: a => txt(`${a.company || ''} ${a.role || ''}`),
    td: (a, { t }) => <td><div className="co">{a.company || t('card.noCompany')}</div><div className="role">{a.role || ''}</div></td> },
  { k: 'status', t: 'th.status', v: a => STAGE_ORDER.get(a.status) ?? null,
    td: (a, { t }) => <td><span className="pill" data-st={a.status}>{stageName(t, a.status)}</span></td> },
  { k: 'workMode', t: 'th.mode', v: a => MODE_ORDER.get(modeOf(a)) ?? null, td: a => <td>{MODE_NAME[modeOf(a)]}</td> },
  // 先 Full-time，再 Contract（按月数，没填月数的排在 Contract 最后）
  { k: 'jobType', t: 'th.type', v: a => (typeOf(a) === DEFAULT_TYPE ? 0 : 1 + (monthsOf(a) || MAX_MONTHS + 1) / 1000),
    td: (a, { t }) => <td>{typeText(t, a)}</td> },
  { k: 'location', t: 'th.location', v: a => txt(a.location), td: a => <td>{a.location || '—'}</td> },
  { k: 'channel', t: 'th.channel', v: a => txt(a.channel), td: a => <td>{a.channel || '—'}</td> },
  { k: 'appliedAt', t: 'th.applied', v: a => (isDay(a.appliedAt) ? a.appliedAt : null),
    td: a => <td className="mono">{isDay(a.appliedAt) ? a.appliedAt : '—'}</td> },
  // 「想投」还没有投递日期，按创建时间排才排得出先后
  { k: 'createdAt', t: 'th.created', v: a => txt(a.createdAt),
    td: (a, { locale }) => <td className="mono" title={createdTitle(a.createdAt, locale)}>{createdDay(a.createdAt) || '—'}</td> },
  { k: 'views', t: 'th.views', v: a => viewsOf(a).length,
    td: (a, { t }) => <td className="mono">{viewsOf(a).length ? t('td.views', { n: viewsOf(a).length }) : '—'}</td> },
  { k: 'lastChange', t: 'th.lastChange', v: a => { const l = lastChange(a); return l ? daysSince(l) : null; },
    td: (a, { t }) => { const l = lastChange(a); return <td className="mono">{l ? t('td.daysAgo', { n: daysSince(l) ?? 0 }) : '—'}</td>; } },
];

interface Props {
  list: readonly Application[];
  sort: SortState | null;
  onSort: (k: string) => void;
  onOpen: (a: Application) => void;
}
export function ListTable({ list, sort, onSort, onOpen }: Props) {
  const { t, locale } = useLang();
  const col = sort ? TABLE_COLS.find(c => c.k === sort.k) ?? null : null;
  const rows = sortRows(list, col ? col.v : null, sort?.dir ?? 1);
  const ctx = { t, locale };
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {TABLE_COLS.map(c => {
              const on = sort?.k === c.k;
              const title = t(on ? (sort.dir === 1 ? 'sort.desc' : 'sort.reset') : 'sort.click');
              return (
                <th key={c.k} data-k={c.k} aria-sort={on ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}>
                  <button className="th-sort" type="button" title={title} onClick={() => onSort(c.k)}>
                    {t(c.t)}<span className="arrow" aria-hidden="true">{on && sort.dir === -1 ? '▼' : '▲'}</span>
                  </button>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map(a => (
            <tr key={a.id} tabIndex={0} onClick={() => onOpen(a)} onKeyDown={e => activate(e, () => onOpen(a))}>
              {TABLE_COLS.map(c => <Cell key={c.k} render={c.td} a={a} ctx={ctx} />)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Cell({ render, a, ctx }: { render: TableCol['td']; a: Application; ctx: Ctx }) {
  return render(a, ctx);
}
