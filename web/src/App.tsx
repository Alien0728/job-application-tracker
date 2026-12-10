import { useCallback, useDeferredValue, useEffect, useEffectEvent, useRef, useState } from 'react';
import { ApplicationDialog, type DialogSession } from './components/ApplicationDialog';
import { Board } from './components/Board';
import { InfoDrawer, UpcomingDrawer } from './components/Drawers';
import { ListTable, TABLE_COLS } from './components/ListTable';
import { Funnel, Header, Summary, Toolbar, type Filter, type View } from './components/Overview';
import { isDay } from './lib/dates';
import { typeText } from './lib/display';
import { regionLabel, SUGGEST, type Lang, type T } from './lib/i18n';
import { isOpen, MODE_NAME, modeOf, regionOf, typeOf } from './lib/records';
import { nextSort, type SortState } from './lib/sort';
import type { Application } from './lib/types';
import { explain, useBoard } from './state/board';
import { useLang } from './state/lang';

const BACKUP_KEY = 'job-tracker.lastBackup';
const EMPTY_FILTER: Filter = { stage: null, q: '', loc: '', mode: '', type: '' };

const readStorage = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };
const writeStorage = (k: string, v: string | null) => {
  try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch { /* 记不住也没关系 */ }
};
// 上次用的视图；第一次打开时手机默认列表
const initialView = (): View => {
  const v = readStorage('jt-view');
  return v === 'board' || v === 'list' ? v : window.innerWidth < 720 ? 'list' : 'board';
};
const initialSort = (): SortState | null => {
  try {
    const v = JSON.parse(readStorage('jt-sort') || 'null');
    if (v && TABLE_COLS.some(c => c.k === v.k) && (v.dir === 1 || v.dir === -1)) return v;
  } catch { /* 坏数据就用默认排序 */ }
  return null;
};

function matches(a: Application, f: Filter, q: string, ignoreStage: boolean, t: T, lang: Lang): boolean {
  if (!ignoreStage && f.stage && a.status !== f.stage) return false;
  if (f.loc && regionOf(a.location) !== f.loc) return false;
  if (f.mode && modeOf(a) !== f.mode) return false;
  if (f.type && typeOf(a) !== f.type) return false;
  if (q) {
    const hay = [a.company, a.role, a.location, regionLabel(lang, regionOf(a.location)), MODE_NAME[modeOf(a)], typeText(t, a), a.channel, a.notes, a.contact, a.nextStep, a.salary]
      .join(' ').toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}
function countBy(apps: readonly Application[], key: (a: Application) => string): Map<string, number> {
  const n = new Map<string, number>();
  for (const a of apps) { const k = key(a); if (k) n.set(k, (n.get(k) ?? 0) + 1); }
  return n;
}

export function App() {
  const { t, lang } = useLang();
  const { state, actions } = useBoard();
  const { apps, loaded, canWrite } = state;
  const [filter, setFilter] = useState<Filter>(EMPTY_FILTER);
  const [view, setView] = useState<View>(initialView);
  const [sort, setSort] = useState<SortState | null>(initialSort);
  const [lastBackup, setLastBackup] = useState(() => readStorage(BACKUP_KEY));
  const [session, setSession] = useState<DialogSession | null>(null);
  const sessionKey = useRef(0);
  // 搜索框打字时先更新输入框，筛选结果稍后再算
  const q = useDeferredValue(filter.q).trim().toLowerCase();

  const locCounts = countBy(apps, a => regionOf(a.location));
  const locs = [...locCounts].sort((x, y) => y[1] - x[1] || x[0].localeCompare(y[0]));
  // 选中的地点已经没有记录了：当作没选
  const f: Filter = filter.loc && !locCounts.has(filter.loc) ? { ...filter, loc: '' } : filter;
  const hasFilter = !!(f.stage || f.loc || f.mode || f.type || f.q.trim());
  const base = apps.filter(a => matches(a, f, q, true, t, lang));
  const list = f.stage ? base.filter(a => a.status === f.stage) : base;
  const upcoming = apps.filter(a => isOpen(a) && isDay(a.nextDate)).toSorted((x, y) => x.nextDate.localeCompare(y.nextDate));

  // 不变的函数：传给卡片（memo）后，打开 / 关闭编辑窗口不会让整个看板重画
  const open = useCallback((a: Application | null) => setSession({ key: ++sessionKey.current, app: a }), []);
  const changeFilter = (patch: Partial<Filter>) => setFilter(p => ({ ...p, ...patch }));
  const clearFilter = () => setFilter(EMPTY_FILTER);
  const pickView = (v: View) => { setView(v); writeStorage('jt-view', v); };
  const pickSort = (k: string) => {
    const next = nextSort(sort, k);
    setSort(next);
    writeStorage('jt-sort', next ? JSON.stringify(next) : null);
  };
  const backedUp = () => {
    const now = new Date().toISOString();
    writeStorage(BACKUP_KEY, now);
    setLastBackup(now);
  };

  // 切回这个页面时重新读取（比如在别的标签页或 SQL 工具里改过）；编辑窗口开着时不打扰
  const onFocus = useEffectEvent(() => { if (loaded && !session) actions.refresh().catch(() => {}); });
  useEffect(() => {
    const handler = () => onFocus();
    window.addEventListener('focus', handler);
    return () => window.removeEventListener('focus', handler);
  }, []);

  let content;
  if (!loaded) {
    content = <div className="state" id="loading"><h3>{t('loading.title')}</h3><p>{t('loading.text')}</p></div>;
  } else if (!apps.length) {
    content = (
      <div className="state">
        <h3>{t('empty.title')}</h3>
        <p>{t(canWrite ? 'empty.text' : 'empty.readonly')}</p>
        {canWrite ? <button className="btn primary" type="button" onClick={() => open(null)}>{t('add.btn')}</button> : null}
      </div>
    );
  } else if (!list.length) {
    content = (
      <div className="state">
        <h3>{t('nomatch.title')}</h3>
        <p>{t('nomatch.text')}</p>
        <button className="btn" type="button" onClick={clearFilter}>{t('filter.clear')}</button>
      </div>
    );
  } else if (view === 'board') {
    content = <Board list={list} stage={f.stage} onOpen={open} />;
  } else {
    content = <ListTable list={list} sort={sort} onSort={pickSort} onOpen={open} />;
  }

  const bannerMsg = state.bootError ? explain(t, state.bootError) : '';
  return (
    <>
      <div className="wrap">
        <Header upcoming={upcoming} lastBackup={lastBackup} onAdd={() => open(null)} />
        <div id="banner" className="banner" hidden={!bannerMsg}>{bannerMsg}</div>
        <Summary />
        <Funnel base={base} stage={f.stage} onStage={stage => changeFilter({ stage })} />
        <Toolbar filter={f} locs={locs} modeCounts={countBy(apps, modeOf)} typeCounts={countBy(apps, typeOf)}
          onChange={changeFilter} onClear={clearFilter} hasFilter={hasFilter} view={view} onView={pickView} />
        <section id="content" aria-live="polite">{content}</section>
      </div>
      <UpcomingDrawer list={upcoming} onOpen={open} />
      <InfoDrawer lastBackup={lastBackup} onBackedUp={backedUp} />
      <ApplicationDialog session={session} onClose={() => setSession(null)} />
      <datalist id="dl-location">{SUGGEST[lang].location.map(v => <option key={v} value={v} />)}</datalist>
      <datalist id="dl-channel">{SUGGEST[lang].channel.map(v => <option key={v} value={v} />)}</datalist>
    </>
  );
}
