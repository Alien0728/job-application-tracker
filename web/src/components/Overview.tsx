import type { CSSProperties } from 'react';
import { daysSince, isDay } from '../lib/dates';
import { regionLabel } from '../lib/i18n';
import { reached, viewsOf } from '../lib/records';
import { JOB_TYPES, MODES, STAGE_KEYS, type Application, type JobType, type Status, type WorkMode } from '../lib/types';
import { stageName } from '../lib/display';
import { useBoard } from '../state/board';
import { useLang } from '../state/lang';

export const STALE_DAYS = 14;

export function Header({ upcoming, lastBackup, onAdd }: { upcoming: readonly Application[]; lastBackup: string | null; onAdd: () => void }) {
  const { t, lang, setLang } = useLang();
  const { state } = useBoard();
  const urgent = upcoming.filter(a => (daysSince(a.nextDate) ?? -1) >= 0).length;   // 今天到期或已过期
  // 有记录但从没备份、或超过 14 天没备份：按钮上亮个小点提醒
  const backupAge = lastBackup ? daysSince(lastBackup.slice(0, 10)) ?? 0 : 0;
  const stale = state.apps.length > 0 && (!lastBackup || backupAge > STALE_DAYS);
  const upTitle = urgent ? t('up.urgent', { n: urgent }) : upcoming.length ? t('up.count', { n: upcoming.length }) : t('up.none');
  return (
    <header className="top">
      <div>
        <h1>{t('app.title')}</h1>
        <p className="sub">{t('app.sub')}</p>
      </div>
      <div className="top-actions">
        <button className="btn" id="langBtn" type="button" lang={lang === 'zh' ? 'en' : 'zh-CN'}
          aria-label={t('lang.aria')} title={t('lang.aria')} onClick={() => setLang(lang === 'en' ? 'zh' : 'en')}>
          {t('lang.btn')}
        </button>
        <button className={urgent ? 'btn urgent' : 'btn'} id="upBtn" type="button" popoverTarget="upPanel" title={upTitle}>
          <span>{t('up.btn')}</span> <span className="count" id="upCount" hidden={!upcoming.length}>{upcoming.length}</span>
        </button>
        <button className={stale ? 'btn nudge' : 'btn'} id="infoBtn" type="button" popoverTarget="infoPanel"
          title={stale ? (lastBackup ? t('backup.stale', { n: backupAge }) : t('backup.never')) : ''}>
          {t('info.btn')}
        </button>
        <button className="btn primary" id="addBtn" type="button" hidden={!state.canWrite} onClick={onAdd}>{t('add.btn')}</button>
      </div>
    </header>
  );
}

function Metric({ label, value, note }: { label: string; value: string | number; note: string }) {
  return (
    <div className="metric">
      <span className="label">{label}</span>
      <span className="value">{value}</span>
      {note ? <span className="note">{note}</span> : null}
    </div>
  );
}

export function Summary() {
  const { t } = useLang();
  const { apps } = useBoard().state;
  const sent = apps.filter(a => a.status !== 'wish');
  const active = apps.filter(a => a.status === 'applied' || a.status === 'review' || a.status === 'assess' || a.status === 'interview');
  const viewed = sent.filter(a => viewsOf(a).length);
  const totalViews = sent.reduce((n, a) => n + viewsOf(a).length, 0);
  const replied = sent.filter(a => reached(a, ['assess', 'interview', 'offer', 'rejected']));
  const interviews = sent.filter(a => reached(a, ['interview', 'offer']));
  const offers = apps.filter(a => a.status === 'offer');
  const thisWeek = sent.filter(a => { const d = isDay(a.appliedAt) ? daysSince(a.appliedAt) : null; return d != null && d >= 0 && d <= 6; });
  const rate = sent.length ? Math.round(replied.length / sent.length * 100) + '%' : '—';
  return (
    <section className="summary" id="summary" aria-label={t('aria.summary')}>
      <Metric label={t('m.sent')} value={sent.length} note={t('m.sentNote', { n: thisWeek.length })} />
      <Metric label={t('m.active')} value={active.length} note={t('m.activeNote')} />
      <Metric label={t('m.viewed')} value={viewed.length} note={totalViews ? t('m.viewedNote', { n: totalViews }) : t('m.none')} />
      <Metric label={t('m.replied')} value={rate} note={sent.length ? `${replied.length} / ${sent.length}` : t('m.notSent')} />
      <Metric label={t('m.interviews')} value={interviews.length} note={t('m.interviewsNote')} />
      <Metric label={t('m.offer')} value={offers.length} note={offers.length ? offers.map(o => o.company).join(t('sep')) : t('m.offerNone')} />
    </section>
  );
}

const ALL_STYLE = { '--c': 'var(--accent)' } as CSSProperties;

export function Funnel({ base, stage, onStage }: { base: readonly Application[]; stage: Status | null; onStage: (s: Status | null) => void }) {
  const { t } = useLang();
  const counts = new Map<string, number>();
  for (const a of base) counts.set(a.status, (counts.get(a.status) ?? 0) + 1);
  return (
    <nav className="funnel" id="funnel" aria-label={t('aria.funnel')}>
      <button className="stage-chip" type="button" aria-pressed={!stage} style={ALL_STYLE} onClick={() => onStage(null)}>
        <span>{t('funnel.all')}</span><span className="n">{base.length}</span>
      </button>
      {STAGE_KEYS.map(k => (
        <button key={k} className="stage-chip" type="button" data-st={k} aria-pressed={stage === k} onClick={() => onStage(stage === k ? null : k)}>
          <span className="dot" /><span>{stageName(t, k)}</span><span className="n">{counts.get(k) ?? 0}</span>
        </button>
      ))}
    </nav>
  );
}

export interface Filter {
  stage: Status | null;
  q: string;
  loc: string;
  mode: WorkMode | '';
  type: JobType | '';
}
export type View = 'board' | 'list';

interface ToolbarProps {
  filter: Filter;
  locs: readonly [string, number][];
  modeCounts: ReadonlyMap<string, number>;
  typeCounts: ReadonlyMap<string, number>;
  onChange: (patch: Partial<Filter>) => void;
  onClear: () => void;
  hasFilter: boolean;
  view: View;
  onView: (v: View) => void;
}
export function Toolbar({ filter, locs, modeCounts, typeCounts, onChange, onClear, hasFilter, view, onView }: ToolbarProps) {
  const { t, lang } = useLang();
  return (
    <div className="toolbar">
      <div className="search">
        <svg viewBox="0 0 24 24" strokeWidth="2" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input id="q" type="search" placeholder={t('search.ph')} aria-label={t('search.aria')} value={filter.q}
          onChange={e => onChange({ q: e.target.value })} />
      </div>
      <select id="locFilter" aria-label={t('filter.locAria')} value={filter.loc} onChange={e => onChange({ loc: e.target.value })}>
        <option value="">{t('filter.allLoc')}</option>
        {locs.map(([l, n]) => <option key={l} value={l}>{t('filter.option', { name: regionLabel(lang, l), n })}</option>)}
      </select>
      <select id="modeFilter" aria-label={t('filter.modeAria')} value={filter.mode} onChange={e => onChange({ mode: e.target.value as WorkMode | '' })}>
        <option value="">{t('filter.allMode')}</option>
        {MODES.map(m => <option key={m.k} value={m.k}>{t('filter.option', { name: m.n, n: modeCounts.get(m.k) ?? 0 })}</option>)}
      </select>
      <select id="typeFilter" aria-label={t('filter.typeAria')} value={filter.type} onChange={e => onChange({ type: e.target.value as JobType | '' })}>
        <option value="">{t('filter.allType')}</option>
        {JOB_TYPES.map(jt => <option key={jt.k} value={jt.k}>{t('filter.option', { name: jt.n, n: typeCounts.get(jt.k) ?? 0 })}</option>)}
      </select>
      <button className="btn" type="button" id="clearFilter" hidden={!hasFilter} onClick={onClear}>{t('filter.clear')}</button>
      <div className="seg" role="group" aria-label={t('aria.view')}>
        <button type="button" id="viewBoard" aria-pressed={view === 'board'} onClick={() => onView('board')}>{t('view.board')}</button>
        <button type="button" id="viewList" aria-pressed={view === 'list'} onClick={() => onView('list')}>{t('view.list')}</button>
      </div>
    </div>
  );
}
