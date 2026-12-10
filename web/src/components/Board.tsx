import { useState, type KeyboardEvent } from 'react';
import { daysSince, isDay, parseDay, sortDays, today } from '../lib/dates';
import { stageName, typeText } from '../lib/display';
import { DEFAULT_MODE, DEFAULT_TYPE, type Application, type Status } from '../lib/types';
import { HAS_APPLIED, isOpen, lastActivity, MODE_NAME, modeOf, statusPatch, typeOf, viewsOf } from '../lib/records';
import { byUpdated } from '../lib/sort';
import { explain, useBoard } from '../state/board';
import { useLang } from '../state/lang';
import { useToast } from '../state/toast';
import { STALE_DAYS } from './Overview';

// 回车 / 空格打开。必须 preventDefault：否则这次按键会落到弹窗里刚获得焦点的按钮上，把弹窗又关掉
export function activate(e: KeyboardEvent, fn: () => void) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(); }
}
export const fmtMD = (lang: string, s: string) => { const d = parseDay(s); return lang === 'en' ? `${d.getDate()}/${d.getMonth() + 1}` : `${d.getMonth() + 1}/${d.getDate()}`; };
export const fmtWeek = (locale: string, s: string) => parseDay(s).toLocaleDateString(locale, { weekday: 'short' });

interface Column {
  n: string;            // 列名的翻译 key
  ks: readonly Status[];
  drop: Status;         // 拖进这一列时改成的状态
  st: Status;
}
const COLUMNS: readonly Column[] = [
  { n: 'st.wish', ks: ['wish'], drop: 'wish', st: 'wish' },
  { n: 'st.applied', ks: ['applied'], drop: 'applied', st: 'applied' },
  { n: 'st.review', ks: ['review'], drop: 'review', st: 'review' },
  { n: 'st.assess', ks: ['assess'], drop: 'assess', st: 'assess' },
  { n: 'st.interview', ks: ['interview'], drop: 'interview', st: 'interview' },
  { n: 'st.offer', ks: ['offer'], drop: 'offer', st: 'offer' },
  { n: 'col.ended', ks: ['rejected', 'closed'], drop: 'rejected', st: 'closed' },
];

// 拖动卡片换状态、卡片上的「+1 查看」
function useCardActions() {
  const { t } = useLang();
  const { actions } = useBoard();
  const toast = useToast();
  const changeStatus = async (a: Application, status: Status) => {
    try {
      const saved = await actions.mutate(a.id, cur => {
        if (cur.status === status) return null;
        const patch: Partial<Application> = statusPatch(cur, status);
        // 进 Review 说明对方至少看过一次
        if (status === 'review' && !viewsOf(cur).length) patch.views = [today()];
        return patch;
      });
      if (saved) toast(`${saved.company} → ${stageName(t, status)}`);
    } catch (e) { toast(t('toast.moveFail', { e: explain(t, e) })); }
  };
  // 记今天一次；还在「已投递」的顺便转到 Review
  const addView = async (a: Application) => {
    try {
      const saved = await actions.mutate(a.id, cur => ({ views: sortDays([...viewsOf(cur), today()]), ...(cur.status === 'applied' ? statusPatch(cur, 'review') : {}) }));
      if (!saved) return;
      toast(t('toast.viewed', { c: saved.company, n: viewsOf(saved).length }) + (a.status === 'applied' && saved.status === 'review' ? t('toast.toReview') : ''));
    } catch (e) { toast(t('toast.viewFail', { e: explain(t, e) })); }
  };
  return { changeStatus, addView };
}

export function Board({ list, stage, onOpen }: { list: readonly Application[]; stage: Status | null; onOpen: (a: Application) => void }) {
  const { changeStatus, addView } = useCardActions();
  const cols = stage ? COLUMNS.filter(c => c.ks.includes(stage)).map(c => ({ ...c, n: 'st.' + stage, st: stage })) : COLUMNS;
  return (
    <div className="board-scroll">
      <div className={stage ? 'board single' : 'board'}>
        {cols.map(col => (
          <BoardColumn key={col.st} col={col} items={list.filter(a => col.ks.includes(a.status)).toSorted(byUpdated)}
            onOpen={onOpen} onDrop={changeStatus} onAddView={addView} />
        ))}
      </div>
    </div>
  );
}

interface ColumnProps {
  col: Column;
  items: readonly Application[];
  onOpen: (a: Application) => void;
  onDrop: (a: Application, status: Status) => void;
  onAddView: (a: Application) => void;
}
function BoardColumn({ col, items, onOpen, onDrop, onAddView }: ColumnProps) {
  const { t } = useLang();
  const { state } = useBoard();
  const [over, setOver] = useState(false);
  const canWrite = state.canWrite;
  return (
    <section className={over ? 'col drop' : 'col'} data-st={col.st} aria-label={t(col.n)}
      onDragOver={canWrite ? e => { e.preventDefault(); setOver(true); } : undefined}
      onDragLeave={canWrite ? e => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); } : undefined}
      onDrop={canWrite ? e => {
        e.preventDefault();
        setOver(false);
        const id = e.dataTransfer.getData('text/plain');
        const a = state.apps.find(x => x.id === id);
        if (a && !col.ks.includes(a.status)) onDrop(a, col.drop);
      } : undefined}>
      <div className="col-head"><span className="name">{t(col.n)}</span><span className="n">{items.length}</span></div>
      {items.length
        ? items.map(a => <Card key={a.id} a={a} onOpen={onOpen} onAddView={onAddView} />)
        : <div className="col-empty">{t(canWrite ? 'col.drop' : 'col.none')}</div>}
    </section>
  );
}

function Card({ a, onOpen, onAddView }: { a: Application; onOpen: (a: Application) => void; onAddView: (a: Application) => void }) {
  const { t, lang, locale } = useLang();
  const { canWrite } = useBoard().state;
  const [dragging, setDragging] = useState(false);
  const since = daysSince(a.appliedAt);
  const idle = daysSince(lastActivity(a)) ?? 0;
  const stale = HAS_APPLIED.includes(a.status) && idle >= STALE_DAYS;
  const views = viewsOf(a);
  const hasNextDate = isDay(a.nextDate);
  const overdue = hasNextDate && (daysSince(a.nextDate) ?? 0) > 0 && isOpen(a);
  return (
    <div className={dragging ? 'card dragging' : 'card'} data-st={a.status} tabIndex={0} role="button" draggable={canWrite || undefined}
      aria-label={t('card.aria', { c: a.company, r: a.role, s: stageName(t, a.status) })}
      onClick={() => onOpen(a)} onKeyDown={e => activate(e, () => onOpen(a))}
      onDragStart={canWrite ? e => { e.dataTransfer.setData('text/plain', a.id); e.dataTransfer.effectAllowed = 'move'; setDragging(true); } : undefined}
      onDragEnd={() => setDragging(false)}>
      <div className="co">{a.company || t('card.noCompany')}</div>
      {a.role ? <div className="role">{a.role}</div> : null}
      <div className="meta">
        {a.status === 'rejected' || a.status === 'closed' ? <span className="pill" data-st={a.status}>{stageName(t, a.status)}</span> : null}
        {modeOf(a) !== DEFAULT_MODE ? <span className="tag mode-tag">{MODE_NAME[modeOf(a)]}</span> : null}
        {typeOf(a) !== DEFAULT_TYPE ? <span className="tag type-tag">{typeText(t, a)}</span> : null}
        {a.location ? <span className="tag">{a.location}</span> : null}
        {a.channel ? <span className="tag">{a.channel}</span> : null}
        {isDay(a.appliedAt) && a.status !== 'wish'
          ? <span className="tag mono">{since === 0 ? t('card.appliedToday') : t('card.appliedDays', { n: since ?? 0 })}</span> : null}
        {views.length
          ? <span className="tag views-tag" title={t('card.lastView', { d: views[views.length - 1] })}>{t('card.views', { n: views.length })}</span> : null}
        {canWrite && HAS_APPLIED.includes(a.status) ? (
          <button className="view-add" type="button" title={t('card.plusOneTitle')} aria-label={t('card.plusOneAria', { c: a.company })}
            onClick={e => { e.stopPropagation(); onAddView(a); }} onKeyDown={e => e.stopPropagation()} onDragStart={e => e.preventDefault()}>
            {t('card.plusOne')}
          </button>
        ) : null}
      </div>
      {stale ? <div className="flag">{t('card.stale', { n: idle })}</div> : null}
      {a.nextStep || hasNextDate ? (
        <div className={overdue ? 'next overdue' : 'next'}>
          {hasNextDate ? <span className="when">{`${fmtMD(lang, a.nextDate)} ${fmtWeek(locale, a.nextDate)}`}</span> : null}
          <span>{a.nextStep || t('card.next')}</span>
        </div>
      ) : null}
    </div>
  );
}
