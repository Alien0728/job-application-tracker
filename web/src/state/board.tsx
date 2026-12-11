import { createContext, use, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, ApiError, UserError, type ImportResult } from '../lib/api';
import { translate, type Lang, type T } from '../lib/i18n';
import type { Application, JobInfo } from '../lib/types';
import { useLang } from './lang';

// 看板的数据和对数据的操作。只有这里知道数据怎么存、怎么和别的标签页同步；组件只用 state / actions。
export interface BoardState {
  apps: Application[];
  loaded: boolean;
  canWrite: boolean;
  /** 连不上服务时的错误（渲染时按当前语言解释） */
  bootError: unknown;
  dbPath: string;
}
export interface BoardActions {
  refresh: () => Promise<void>;
  /** 保存一条记录。base 是这次修改所依据的版本（updatedAt），新增时是 null。
   *  服务器发现版本变了会回 409：这里先把最新的记录（或删除）同步进来，再把错误抛给调用方。 */
  put: (rec: Application, base: string | null) => Promise<Application>;
  remove: (id: string) => Promise<void>;
  /** 卡片上的快捷操作（拖动、+1 查看）：根据最新的记录算出要改什么；数据旧了就拿最新记录重算，不会把别处的修改冲掉 */
  mutate: (id: string, fn: (cur: Application) => Partial<Application> | null) => Promise<Application | null>;
  importBackup: (list: unknown[]) => Promise<ImportResult>;
  /** 读职位链接里的公司、职位等（服务器去请求那个页面），不改数据 */
  jobInfo: (url: string) => Promise<JobInfo>;
}
interface BoardContextValue {
  state: BoardState;
  actions: BoardActions;
}
const BoardContext = createContext<BoardContextValue | null>(null);

export const explain = (t: T, e: unknown): string =>
  e instanceof UserError || (e instanceof ApiError && !e.offline && e.message) ? (e as Error).message : t('err.offline');

const path = (id: string) => '/api/applications/' + encodeURIComponent(id);

export function BoardProvider({ children }: { children: ReactNode }) {
  const { lang } = useLang();
  const [apps, setApps] = useState<Application[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [canWrite, setCanWrite] = useState(true);
  const [bootError, setBootError] = useState<unknown>(null);
  const [dbPath, setDbPath] = useState('');

  // 操作是异步的（等服务器、重试），要读到最新的语言，所以放在 ref 里，渲染完再同步
  const langRef = useRef<Lang>(lang);
  useLayoutEffect(() => { langRef.current = lang; }, [lang]);

  // 这些操作只用 ref 和 setState，整个页面生命周期里不变：组件拿到的 actions 永远是同一个对象
  const [ctl] = useState(() => {
    let current: Application[] = [];
    let loadedNow = false;
    // 每次改数据加一。刷新回来时如果中间有过别的刷新或保存，这次的结果已经旧了，丢掉
    let version = 0;
    const commit = (next: Application[]) => { current = next; version++; setApps(next); };
    const upsert = (rec: Application) => {
      const i = current.findIndex(a => a.id === rec.id);
      commit(i < 0 ? [...current, rec] : current.with(i, rec));
    };
    const drop = (id: string) => commit(current.filter(a => a.id !== id));
    const tr: T = (key, vars) => translate(langRef.current, key, vars);
    const call = <R,>(method: string, p: string, body?: unknown) =>
      api<R>(langRef.current, method, p, body, s => tr('err.http', { s }));

    // 通知同一浏览器里的其他标签页：数据变了，重新读一次
    let chan: BroadcastChannel | null = null;
    const announce = () => { try { chan?.postMessage('changed'); } catch { /* 频道已关 */ } };

    const refresh = async () => {
      const started = ++version;
      const list = await call<Application[]>('GET', '/api/applications');
      if (version === started) commit(list);
      loadedNow = true;
      setLoaded(true);
      setBootError(null);
    };
    const put: BoardActions['put'] = async (rec, base) => {
      try {
        const saved = await call<Application>('PUT', path(rec.id), { ...rec, baseUpdatedAt: base });
        upsert(saved);
        setBootError(null);
        announce();
        return saved;
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) {
          const cur = e.data?.current;
          if (cur) upsert(cur); else drop(rec.id);
        }
        throw e;
      }
    };
    const actions: BoardActions = {
      refresh,
      put,
      async remove(id) {
        await call('DELETE', path(id));
        drop(id);
        announce();
      },
      async mutate(id, fn) {
        for (let attempt = 0; attempt < 3; attempt++) {
          const cur = current.find(a => a.id === id);
          if (!cur) throw new UserError(tr('err.goneElsewhere'));
          const patch = fn(cur);
          if (!patch) return null;
          try {
            return await put({ ...cur, ...patch }, cur.updatedAt);
          } catch (e) {
            if (!(e instanceof ApiError && e.status === 409)) throw e;   // 409：put 已经换成最新记录，重算一次
          }
        }
        throw new UserError(tr('err.busy'));
      },
      async importBackup(list) {
        const res = await call<ImportResult>('POST', '/api/import', { applications: list });
        await refresh();
        announce();
        return res;
      },
      jobInfo: url => call<JobInfo>('POST', '/api/job-info', { url }),
    };

    // 页面打开时：读数据库位置和全部记录；连不上就只读，并在页面顶部提示。
    // 别的标签页保存后马上同步（不用等切回来）。返回值用来关掉（开发模式下 StrictMode 会挂载两次）
    const start = () => {
      let stopped = false;
      const ch = typeof BroadcastChannel === 'function' ? new BroadcastChannel('job-tracker') : null;
      chan = ch;
      if (ch) ch.onmessage = () => { if (loadedNow) refresh().catch(() => {}); };
      (async () => {
        try {
          const info = await call<{ dbPath: string }>('GET', '/api/info');
          if (stopped) return;
          setDbPath(info.dbPath);
          await refresh();
        } catch (e) {
          if (stopped) return;
          loadedNow = true;
          setLoaded(true);
          setCanWrite(false);
          setBootError(e);
        }
      })();
      return () => { stopped = true; ch?.close(); if (chan === ch) chan = null; };
    };
    return { actions, start };
  });

  useEffect(() => ctl.start(), [ctl]);

  const value = useMemo(
    () => ({ state: { apps, loaded, canWrite, bootError, dbPath }, actions: ctl.actions }),
    [apps, loaded, canWrite, bootError, dbPath, ctl],
  );
  return <BoardContext value={value}>{children}</BoardContext>;
}

export function useBoard(): BoardContextValue {
  const v = use(BoardContext);
  if (!v) throw new Error('useBoard 必须在 BoardProvider 里用');
  return v;
}
