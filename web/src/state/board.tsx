import { createContext, use, useEffect, useRef, useState, type ReactNode } from 'react';
import { api, ApiError, UserError, type ImportResult } from '../lib/api';
import type { T } from '../lib/i18n';
import type { Application } from '../lib/types';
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
  const { lang, t } = useLang();
  const [apps, setApps] = useState<Application[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [canWrite, setCanWrite] = useState(true);
  const [bootError, setBootError] = useState<unknown>(null);
  const [dbPath, setDbPath] = useState('');

  // 异步操作（mutate 的重试、BroadcastChannel 回调）要读最新值，用 ref 跟着 state
  const appsRef = useRef(apps);
  const loadedRef = useRef(false);
  const langRef = useRef(lang);
  langRef.current = lang;
  const tRef = useRef(t);
  tRef.current = t;
  const commit = (next: Application[]) => { appsRef.current = next; setApps(next); };
  const upsert = (rec: Application) => {
    const list = appsRef.current;
    const i = list.findIndex(a => a.id === rec.id);
    commit(i < 0 ? [...list, rec] : list.with(i, rec));
  };
  const drop = (id: string) => commit(appsRef.current.filter(a => a.id !== id));
  const call = <R,>(method: string, p: string, body?: unknown) =>
    api<R>(langRef.current, method, p, body, s => tRef.current('err.http', { s }));

  // 通知同一浏览器里的其他标签页：数据变了，重新读一次
  const chan = useRef<BroadcastChannel | null>(null);
  const announce = () => { try { chan.current?.postMessage('changed'); } catch { /* 标签页关了 */ } };

  const refresh = async () => {
    commit(await call<Application[]>('GET', '/api/applications'));
    loadedRef.current = true;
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
  const remove = async (id: string) => {
    await call('DELETE', path(id));
    drop(id);
    announce();
  };
  const mutate: BoardActions['mutate'] = async (id, fn) => {
    for (let attempt = 0; attempt < 3; attempt++) {
      const cur = appsRef.current.find(a => a.id === id);
      if (!cur) throw new UserError(tRef.current('err.goneElsewhere'));
      const patch = fn(cur);
      if (!patch) return null;
      try {
        return await put({ ...cur, ...patch }, cur.updatedAt);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
      }
    }
    throw new UserError(tRef.current('err.busy'));
  };
  const importBackup = async (list: unknown[]) => {
    const res = await call<ImportResult>('POST', '/api/import', { applications: list });
    await refresh();
    announce();
    return res;
  };

  // 启动：读数据库位置和全部记录；连不上就只读，并在页面顶部提示
  // 别的标签页保存后马上同步（不用等切回来）
  useEffect(() => {
    const ch = typeof BroadcastChannel === 'function' ? new BroadcastChannel('job-tracker') : null;
    chan.current = ch;
    if (ch) ch.onmessage = () => { if (loadedRef.current) refresh().catch(() => {}); };
    (async () => {
      try {
        const info = await call<{ dbPath: string }>('GET', '/api/info');
        setDbPath(info.dbPath);
        await refresh();
      } catch (e) {
        loadedRef.current = true;
        setLoaded(true);
        setCanWrite(false);
        setBootError(e);
      }
    })();
    return () => { ch?.close(); chan.current = null; };
    // 只在页面打开时跑一次；里面用到的值都从 ref 读
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <BoardContext
      value={{
        state: { apps, loaded, canWrite, bootError, dbPath },
        actions: { refresh, put, remove, mutate, importBackup },
      }}
    >
      {children}
    </BoardContext>
  );
}

export function useBoard(): BoardContextValue {
  const v = use(BoardContext);
  if (!v) throw new Error('useBoard 必须在 BoardProvider 里用');
  return v;
}
