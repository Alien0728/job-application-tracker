import { useRef, type ChangeEvent, type ReactNode } from 'react';
import { daysSince, parseDay } from '../lib/dates';
import { exportBackup, exportCsv } from '../lib/display';
import type { Application } from '../lib/types';
import { explain, useBoard } from '../state/board';
import { useLang } from '../state/lang';
import { useToast } from '../state/toast';
import { activate, fmtWeek } from './Board';

// 右侧滑出的弹层（原生 popover，点外面或按 Esc 关闭）
function Drawer({ id, title, panelRef, children }: { id: string; title: string; panelRef?: React.Ref<HTMLDivElement>; children: ReactNode }) {
  const { t } = useLang();
  return (
    <div className="drawer" id={id} popover="auto" aria-labelledby={id + 'Title'} ref={panelRef}>
      <div className="drawer-head">
        <h2 id={id + 'Title'}>{title}</h2>
        <button type="button" className="x" popoverTarget={id} popoverTargetAction="hide" aria-label={t('close')}>×</button>
      </div>
      <div className="drawer-body">{children}</div>
    </div>
  );
}

export function UpcomingDrawer({ list, onOpen }: { list: readonly Application[]; onOpen: (a: Application) => void }) {
  const { t, locale } = useLang();
  const panel = useRef<HTMLDivElement>(null);
  const open = (a: Application) => {
    if (panel.current?.matches(':popover-open')) panel.current.hidePopover();
    onOpen(a);
  };
  return (
    <Drawer id="upPanel" title={t('up.btn')} panelRef={panel}>
      <ul className="up-list" id="upcoming">
        {list.map(a => {
          const d = daysSince(a.nextDate) ?? 0;
          const day = parseDay(a.nextDate);
          const sub = d > 0 ? t('up.overdue', { n: d, c: a.company }) : d === 0 ? t('up.today', { c: a.company }) : `${fmtWeek(locale, a.nextDate)} · ${a.company}`;
          return (
            <li key={a.id} className={'up-item' + (d > 0 ? ' overdue' : d === 0 ? ' today' : '')} tabIndex={0} role="button"
              onClick={() => open(a)} onKeyDown={e => activate(e, () => open(a))}>
              <div className="up-date"><b>{day.getDate()}</b>{day.toLocaleDateString(locale, { month: 'short' })}</div>
              <div className="up-text"><div className="t">{a.nextStep || t('up.follow')}</div><div className="s">{sub}</div></div>
            </li>
          );
        })}
      </ul>
      <p className="muted" id="upEmpty" hidden={list.length > 0}>{t('up.empty')}</p>
    </Drawer>
  );
}

export function InfoDrawer({ lastBackup, onBackedUp }: { lastBackup: string | null; onBackedUp: () => void }) {
  const { t } = useLang();
  const { state, actions } = useBoard();
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const { apps } = state;
  const onImport = async (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = '';
    if (!f) return;
    let list: unknown;
    try {
      const data = JSON.parse(await f.text());
      list = Array.isArray(data) ? data : data.applications;
    } catch { list = null; }
    if (!Array.isArray(list)) { toast(t('import.fail', { e: t('import.badFile') })); return; }
    try {
      const res = await actions.importBackup(list);
      toast(t('import.done', { a: res.added, u: res.updated }) + (res.unchanged ? t('import.unchanged', { n: res.unchanged }) : '')
        + (res.skipped ? t('import.skipped', { n: res.skipped }) : ''));
    } catch (err) { toast(t('import.fail', { e: explain(t, err) })); }
  };
  return (
    <Drawer id="infoPanel" title={t('info.btn')}>
      <div className="panel">
        <h3>{t('info.backupTitle')}</h3>
        <p className="muted mono" id="lastBackup">
          {lastBackup ? t('backup.last', { d: lastBackup.slice(0, 10) }) : t(apps.length ? 'backup.never' : 'backup.noRecords')}
        </p>
        <div className="drawer-actions">
          <button className="btn" id="backupBtn" type="button" disabled={!apps.length} onClick={() => { exportBackup(t, apps); onBackedUp(); toast(t('toast.backup')); }}>
            {t('info.backup')}
          </button>
          <button className="btn" id="importBtn" type="button" onClick={() => file.current?.click()}>{t('info.import')}</button>
          <button className="btn" id="exportBtn" type="button" disabled={!apps.length} onClick={() => exportCsv(t, apps)}>{t('info.csv')}</button>
          <input type="file" id="importFile" accept=".json,application/json" hidden ref={file} onChange={onImport} />
        </div>
        <p className="muted">{t('info.backupNote')}</p>
      </div>
      <div className="panel">
        <h3>{t('info.whereTitle')}</h3>
        <p className="muted">{t('info.whereText')}</p>
        <p className="muted mono" id="dbPath" style={{ overflowWrap: 'anywhere' }}>{state.dbPath ? t('db.path', { p: state.dbPath }) : ''}</p>
      </div>
      <div className="panel">
        <h3>{t('info.stagesTitle')}</h3>
        <p className="muted">{t('info.stagesText')}</p>
      </div>
    </Drawer>
  );
}
