import { useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { flushSync } from 'react-dom';
import { ApiError, UserError } from '../lib/api';
import { isDay, sortDays, today } from '../lib/dates';
import { stageName } from '../lib/display';
import { RESUME_OPTIONS, resumeLabel, type T } from '../lib/i18n';
import {
  applyEdits, clashes, differs, edited, fieldsOf, guessMode, mergeViews, MODE_NAME, modeOf, newId,
  NEW_STAGES, NOT_SENT, statusPatch, TYPE_NAME, typeOf, viewsOf,
} from '../lib/records';
import {
  FIELDS, JOB_TYPES, MAX_MONTHS, MODES, STAGE_KEYS,
  type Application, type Field, type FormKey, type FormValues, type JobType, type Status, type WorkMode,
} from '../lib/types';
import { explain, useBoard } from '../state/board';
import { useLang } from '../state/lang';
import { useToast } from '../state/toast';

export interface DialogSession {
  key: number;
  app: Application | null;   // null = 新增
}

// 原生 <dialog>：打开时 showModal，关上时 close。点遮罩不关；Esc 和 × / 取消一样（见表单里的 requestClose）
export function ApplicationDialog({ session, onClose }: { session: DialogSession | null; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (!session) { if (d.open) d.close(); return; }
    if (!d.open) d.showModal();
    // showModal 之后立刻同步聚焦，不用定时器：定时器晚到时会把正在打字的光标抢回「公司」。
    // 编辑时聚焦标题，不要让焦点落在右上角的 ×（一按回车就关了）
    d.querySelector<HTMLElement>(session.app ? '#dlgTitle' : '#f-company')?.focus();
  }, [session]);
  return (
    <dialog id="dlg" ref={ref} aria-labelledby="dlgTitle" {...{ closedby: 'none' }} onCancel={e => e.preventDefault()}>
      {session ? <ApplicationForm key={session.key} app={session.app} onClose={onClose} /> : null}
    </dialog>
  );
}

type Msg = ((t: T) => string) | null;   // 存成函数：切换语言时提示也跟着换
type Values = Record<Field, string>;

function collect(values: Values, status: Status, workMode: WorkMode, jobType: JobType, views: string[]): FormValues {
  const v = Object.fromEntries(FIELDS.map(f => [f, values[f].trim()])) as Values;
  if (v.url && !/^https?:\/\//i.test(v.url)) v.url = 'https://' + v.url;
  if (jobType !== 'contract') v.contractMonths = '';   // 全职没有合同期
  return { ...v, status, workMode, jobType, views: [...views] };
}
function initial(app: Application | null) {
  const values = fieldsOf(app);
  if (!app) values.appliedAt = today();
  return { values, status: app?.status || ('applied' as Status), workMode: modeOf(app), jobType: typeOf(app), views: sortDays(viewsOf(app)) };
}
const KEY_LABEL: Partial<Record<FormKey, string>> = { status: 'fs.status', workMode: 'f.workMode', jobType: 'f.jobType', contractMonths: 'f.contractMonths' };
const labelOf = (t: T, k: FormKey) => t(KEY_LABEL[k] ?? 'f.' + k);
function shown(t: T, k: FormKey, v: unknown): string {
  if (k === 'status') return stageName(t, String(v));
  if (k === 'workMode') return MODE_NAME[v as WorkMode] ?? String(v);
  if (k === 'jobType') return TYPE_NAME[v as JobType] ?? String(v);
  if (k === 'resume') return resumeLabel(t, String(v ?? ''));
  return String(v ?? '');
}
const short = (t: T, s: string) => { const x = s || t('err.emptyValue'); return x.length > 24 ? x.slice(0, 24) + '…' : x; };
const MONTHS_RE = /^\d+$/;

function ApplicationForm({ app, onClose }: { app: Application | null; onClose: () => void }) {
  const { t, lang } = useLang();
  const { state, actions } = useBoard();
  const toast = useToast();
  const { canWrite } = state;
  const editing = app?.id ?? null;

  const [init] = useState(() => initial(app));
  // 打开编辑时这条记录的样子；保存时只提交相对它改过的字段
  const [base, setBase] = useState<Application | null>(() => (app ? structuredClone(app) : null));
  const [values, setValues] = useState<Values>(init.values);
  const [status, setStatus] = useState<Status>(init.status);
  const [workMode, setWorkMode] = useState<WorkMode>(init.workMode);
  const [jobType, setJobType] = useState<JobType>(init.jobType);
  const [views, setViews] = useState<string[]>(init.views);
  const [viewDate, setViewDate] = useState(today);
  const [msg, setMsg] = useState<Msg>(null);
  const [cancelArmed, setCancelArmed] = useState(false);
  const [deleteArmed, setDeleteArmed] = useState(false);
  const [saving, setSaving] = useState(false);
  const [snap] = useState(() => JSON.stringify(collect(init.values, init.status, init.workMode, init.jobType, init.views)));
  // 这些只影响下一次操作怎么处理，不影响显示，用 ref
  const modeTouched = useRef(!!app);              // 手动选过方式后，就不再根据地点自动猜
  const keptApplied = useRef(init.values.appliedAt);   // 新增时切到「想投」清空前的投递日期，切回「已投递」时还原
  const autoDate = useRef(false);                  // 编辑时切状态自动补的投递日期，切回「想投 / 已放弃」就撤回
  const autoView = useRef(false);                  // 选 Review 时自动补的那一次查看，切走就撤回
  const monthsInput = useRef<HTMLInputElement>(null);
  const cancelBtn = useRef<HTMLButtonElement>(null);

  const say = (fn: (tt: T) => string) => setMsg(() => fn);
  const formValues = () => collect(values, status, workMode, jobType, views);
  const set = (f: Field, v: string) => setValues(p => ({ ...p, [f]: v }));

  function pickStatus(k: Status, curViews = views) {
    let d = values.appliedAt;
    if (!editing) {
      // 新增：想投还没投，不填日期；已投递默认今天
      if (k === 'applied') { if (!d) d = keptApplied.current || today(); }
      else { if (d) keptApplied.current = d; d = ''; }
    } else if (!NOT_SENT.includes(k)) {
      // 编辑：投递日期只补空的，从不清空或改写
      if (!d) { d = today(); autoDate.current = true; }
    } else if (autoDate.current) { d = ''; autoDate.current = false; }
    set('appliedAt', d);
    if (k === 'review' && !curViews.length) { setViews([today()]); autoView.current = true; }
    else if (k !== 'review' && autoView.current) { setViews([]); autoView.current = false; }
    else setViews(curViews);
    setStatus(k);
  }
  function addView() {
    const d = viewDate || today();
    if (!isDay(d)) return;
    const next = sortDays([...views, d]);
    autoView.current = false;
    if (editing && status === 'applied') pickStatus('review', next); else setViews(next);
  }
  function pickType(k: JobType) {
    const was = jobType;
    flushSync(() => setJobType(k));
    if (k === 'contract' && was !== k) monthsInput.current?.focus();
  }
  // 关闭（×、取消、Esc）：有没保存的修改时先提醒，再点一次才真的关
  function requestClose() {
    const dirty = canWrite && JSON.stringify(formValues()) !== snap;
    if (!dirty || cancelArmed) { onClose(); return; }
    setCancelArmed(true);
    say(tt => tt('err.unsaved'));
    cancelBtn.current?.focus();
  }

  // 冲突后：我没改的字段换成最新值，我改过的保持不动；以后以最新版本为准
  function adoptLatest(mine: FormValues, b: Application, now: Application) {
    const latest = fieldsOf(now);
    setValues(p => Object.fromEntries(FIELDS.map(f => [f, edited(f, mine, b) ? p[f] : latest[f]])) as Values);
    if (!edited('status', mine, b)) setStatus(now.status);
    if (!edited('workMode', mine, b)) setWorkMode(modeOf(now));
    if (!edited('jobType', mine, b)) setJobType(typeOf(now));
    setViews(differs('views', mine.views, b.views) ? mergeViews(b.views, mine.views, viewsOf(now)) : sortDays(viewsOf(now)));
    setBase(structuredClone(now));
    autoDate.current = false;
    autoView.current = false;
  }
  async function saveEdit(mine: FormValues, b: Application): Promise<{ saved: Application; merged: boolean }> {
    let cur = b;
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        return { saved: await actions.put(applyEdits(cur, mine, b), cur.updatedAt), merged: attempt > 0 };
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
        const now = e.data?.current;
        if (!now) throw new UserError(t('err.goneNotSaved'));
        // 两边改了同一个字段、改成的值又不一样：不替用户做决定，让他看一眼再保存
        const clash = clashes(mine, b, now);
        if (clash.length) {
          adoptLatest(mine, b, now);
          throw new UserError(t('err.clash', {
            list: clash.map(k => t('err.clashItem', { l: labelOf(t, k), v: short(t, shown(t, k, now[k])) })).join(t('sep')),
          }));
        }
        cur = now;
      }
    }
    throw new UserError(t('err.busy'));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!canWrite) return;
    const mine = formValues();
    if (!mine.company || !mine.role) {
      say(tt => tt('err.required'));
      document.getElementById(mine.company ? 'f-role' : 'f-company')?.focus();
      return;
    }
    const m = mine.contractMonths;
    if (mine.jobType === 'contract' && (monthsInput.current?.validity.badInput || (m && !(MONTHS_RE.test(m) && +m >= 1 && +m <= MAX_MONTHS)))) {
      say(tt => tt('err.months', { max: MAX_MONTHS }));
      monthsInput.current?.focus();
      return;
    }
    setSaving(true);
    try {
      if (editing && base) {
        const { merged } = await saveEdit(mine, base);
        onClose();
        toast(t(merged ? 'toast.savedMerged' : 'toast.saved'));
      } else {
        if (mine.status === 'applied' && !mine.appliedAt) mine.appliedAt = today();
        const now = new Date().toISOString();
        const rec = { ...mine, id: newId(), ...statusPatch({ history: [], appliedAt: mine.appliedAt }, mine.status), createdAt: now, updatedAt: now };
        await actions.put(rec, null);
        onClose();
        toast(t('toast.added', { c: mine.company }));
      }
    } catch (err) {
      const why = explain(t, err);
      say(tt => tt('toast.saveFail', { e: why }));
    } finally {
      setSaving(false);
    }
  }
  async function remove() {
    if (!editing) return;
    if (!deleteArmed) { setDeleteArmed(true); return; }
    const name = values.company;
    try {
      await actions.remove(editing);
      onClose();
      toast(t('toast.deleted', { c: name }));
    } catch (err) {
      const why = explain(t, err);
      say(tt => tt('toast.deleteFail', { e: why }));
    }
  }
  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') { e.preventDefault(); requestClose(); }
  }

  // 别的标签页改过或删掉了这条：保存前先提示（保存时会自动合并）
  const current = editing ? state.apps.find(a => a.id === editing) : undefined;
  const hint: Msg = !editing || !base || saving ? null
    : !current ? tt => tt('err.goneHint')
    : current.updatedAt !== base.updatedAt ? tt => tt('err.changedHint') : null;
  const shownMsg = msg ?? hint;

  let url = values.url.trim();
  if (url && !/^https?:\/\//i.test(url)) url = 'https://' + url;
  const statuses = editing ? STAGE_KEYS : STAGE_KEYS.filter(k => NEW_STAGES.includes(k));
  const history = base?.history ?? [];
  const n = views.length;
  const disabled = !canWrite;

  const text = (f: Field, extra: { type?: string; list?: string; placeholder?: string; onChange?: (v: string) => void } = {}) => (
    <input id={'f-' + f} type={extra.type} list={extra.list} autoComplete="off" placeholder={extra.placeholder} disabled={disabled}
      value={values[f]} onChange={e => { set(f, e.target.value); extra.onChange?.(e.target.value); }} />
  );

  return (
    <form className="dlg" id="form" noValidate onSubmit={submit} onKeyDown={onKeyDown}>
      <div className="dlg-head">
        <h2 id="dlgTitle" tabIndex={-1}>{t(editing ? 'dlg.edit' : 'dlg.add')}</h2>
        <button type="button" className="x" id="dlgClose" aria-label={t('close')} onClick={requestClose}>×</button>
      </div>
      <div className="dlg-body">
        <div className="fs">
          <div className="fs-title">{t('fs.status')}</div>
          <div className="status-pick" id="statusPick" role="group" aria-label={t('fs.status')}>
            {statuses.map(k => (
              <button key={k} type="button" data-st={k} aria-pressed={status === k} disabled={disabled} onClick={() => pickStatus(k)}>{stageName(t, k)}</button>
            ))}
          </div>
        </div>
        <div className="fs">
          <div className="fs-title">{t('fs.views')}</div>
          <div className="views-row">
            <span className="views-count mono" id="viewsCount">{n}</span>
            <span className="muted" id="viewsNote">{n ? t('views.note', { n, d: views[n - 1] }) : t('views.noneNote')}</span>
            <span style={{ flex: 1 }} />
            <input id="f-viewDate" type="date" aria-label={t('views.dateAria')} disabled={disabled} value={viewDate} onChange={e => setViewDate(e.target.value)} />
            <button type="button" className="btn" id="viewAddBtn" hidden={disabled} onClick={addView}>{t('views.add')}</button>
          </div>
          <ul className="view-list" id="viewDates">
            {views.map((d, i) => ({ d, i })).reverse().map(({ d, i }) => (
              <li key={i}>
                {d}
                {canWrite ? (
                  <button type="button" aria-label={t('views.delAria', { d })} title={t('views.delTitle')}
                    onClick={() => { setViews(v => v.filter((_, j) => j !== i)); autoView.current = false; }}>×</button>
                ) : null}
              </li>
            ))}
          </ul>
          <span className="muted" style={{ fontSize: 12 }}>{t('views.hint')}</span>
        </div>
        <div className="fs">
          <div className="fs-title">{t('fs.job')}</div>
          <div className="grid2">
            <div className="field"><label htmlFor="f-company"><span>{t('f.company')}</span> <span className="req">*</span></label>{text('company')}</div>
            <div className="field"><label htmlFor="f-role"><span>{t('f.role')}</span> <span className="req">*</span></label>{text('role')}</div>
            <div className="field">
              <label htmlFor="f-location">{t('f.location')}</label>
              {text('location', {
                list: 'dl-location', placeholder: t('ph.location'),
                onChange: v => { if (modeTouched.current) return; const g = guessMode(v); if (g) setWorkMode(g); },
              })}
            </div>
            <div className="field">
              <span className="label" id="modeLabel" style={{ fontSize: '12.5px', fontWeight: 500 }}>{t('f.workMode')}</span>
              <div className="mode-pick" id="modePick" role="group" aria-labelledby="modeLabel">
                {MODES.map(m => (
                  <button key={m.k} type="button" aria-pressed={workMode === m.k} disabled={disabled}
                    onClick={() => { setWorkMode(m.k); modeTouched.current = true; }}>{m.n}</button>
                ))}
              </div>
            </div>
            <div className="field">
              <span className="label" id="typeLabel" style={{ fontSize: '12.5px', fontWeight: 500 }}>{t('f.jobType')}</span>
              <div className="type-row">
                <div className="mode-pick" id="typePick" role="group" aria-labelledby="typeLabel">
                  {JOB_TYPES.map(jt => (
                    <button key={jt.k} type="button" aria-pressed={jobType === jt.k} disabled={disabled} onClick={() => pickType(jt.k)}>{jt.n}</button>
                  ))}
                </div>
                <span className="months" id="monthsBox" hidden={jobType !== 'contract'}>
                  <input id="f-contractMonths" ref={monthsInput} type="number" min={1} max={MAX_MONTHS} step={1} inputMode="numeric"
                    placeholder={t('months.ph')} aria-label={t('months.aria')} disabled={disabled}
                    value={values.contractMonths} onChange={e => set('contractMonths', e.target.value)} />
                  <span aria-hidden="true">{t('months.unit')}</span>
                </span>
              </div>
            </div>
            <div className="field"><label htmlFor="f-channel">{t('f.channel')}</label>{text('channel', { list: 'dl-channel', placeholder: t('ph.channel') })}</div>
            <div className="field"><label htmlFor="f-salary">{t('f.salary')}</label>{text('salary', { placeholder: t('ph.salary') })}</div>
            <div className="field">
              <label htmlFor="f-appliedAt">{t('f.appliedAt')}</label>
              {text('appliedAt', { type: 'date', onChange: () => { autoDate.current = false; } })}
              <span className="hint">{t('hint.appliedAt')}</span>
            </div>
            <div className="field full">
              <label htmlFor="f-url">{t('f.url')}</label>
              <div className="url-row">
                {text('url', { type: 'url', placeholder: 'https://' })}
                <a className="btn" id="urlOpen" target="_blank" rel="noopener noreferrer" hidden={!url} href={url || undefined} title={url || undefined}>{t('url.open')}</a>
              </div>
            </div>
          </div>
        </div>
        <div className="fs">
          <div className="fs-title">{t('fs.material')}</div>
          <div className="grid2">
            <div className="field">
              <label htmlFor="f-resume">{t('f.resume')}</label>
              <select id="f-resume" disabled={disabled} value={values.resume} onChange={e => set('resume', e.target.value)}>
                {RESUME_OPTIONS.map(o => <option key={o.value} value={o.value}>{t(o.key)}</option>)}
                {values.resume && !RESUME_OPTIONS.some(o => o.value === values.resume) ? <option value={values.resume}>{values.resume}</option> : null}
              </select>
            </div>
            <div className="field"><label htmlFor="f-contact">{t('f.contact')}</label>{text('contact', { placeholder: t('ph.contact') })}</div>
          </div>
        </div>
        <div className="fs">
          <div className="fs-title">{t('fs.next')}</div>
          <div className="grid2">
            <div className="field"><label htmlFor="f-nextStep">{t('f.nextStep')}</label>{text('nextStep', { placeholder: t('ph.nextStep') })}</div>
            <div className="field"><label htmlFor="f-nextDate">{t('f.nextDate')}</label>{text('nextDate', { type: 'date' })}</div>
            <div className="field full">
              <label htmlFor="f-notes">{t('f.notes')}</label>
              <textarea id="f-notes" placeholder={t('ph.notes')} disabled={disabled} value={values.notes} onChange={e => set('notes', e.target.value)} />
            </div>
          </div>
        </div>
        <div className="fs" id="historyBox" hidden={!history.length}>
          <div className="fs-title">{t('fs.history')}</div>
          <ul className="timeline" id="timeline">
            {history.toReversed().map((x, i) => (
              <li key={i} data-st={x.status}><span className="d">{x.at}</span><span>{stageName(t, x.status)}</span></li>
            ))}
          </ul>
        </div>
      </div>
      <div className="dlg-foot">
        <button type="button" className={deleteArmed ? 'btn danger armed' : 'btn danger'} id="delBtn" hidden={!editing || !canWrite} onClick={remove}>
          {t(deleteArmed ? 'btn.confirmDelete' : 'btn.delete')}
        </button>
        <span className="err" id="formErr" lang={lang === 'en' ? 'en' : undefined}>{shownMsg ? shownMsg(t) : ''}</span>
        <span className="spacer" />
        <button type="button" className={cancelArmed ? 'btn danger armed' : 'btn'} id="cancelBtn" ref={cancelBtn} onClick={requestClose}>
          {t(cancelArmed ? 'btn.discard' : 'btn.cancel')}
        </button>
        <button type="submit" className="btn primary" id="saveBtn" hidden={!canWrite} disabled={saving}>{t('btn.save')}</button>
      </div>
    </form>
  );
}
