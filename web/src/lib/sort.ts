import type { Application } from './types';

export type SortDir = 1 | -1;
export interface SortState {
  k: string;
  dir: SortDir;
}
export type SortValue = string | number | null;

export const byUpdated = (x: Application, y: Application): number => String(y.updatedAt || '').localeCompare(String(x.updatedAt || ''));
// 列表默认：最新创建的在前（编辑旧记录不会把它顶到最上面）
export const byCreated = (x: Application, y: Application): number =>
  String(y.createdAt || '').localeCompare(String(x.createdAt || '')) || byUpdated(x, y);

const collator = new Intl.Collator(['zh-CN', 'en'], { numeric: true, sensitivity: 'base' });
const HAN = /^\s*\p{Script=Han}/u;

// 点表头排序。空值总排在最后；英文名在前，中文按拼音排在后
export function sortRows(list: readonly Application[], value: ((a: Application) => SortValue) | null, dir: SortDir): Application[] {
  if (!value) return list.toSorted(byCreated);
  return list
    .map(a => ({ a, v: value(a) }))
    .sort((x, y) => {
      if (x.v == null || y.v == null) return x.v == null && y.v == null ? byCreated(x.a, y.a) : x.v == null ? 1 : -1;
      const c = typeof x.v === 'number' && typeof y.v === 'number'
        ? x.v - y.v
        : Number(HAN.test(String(x.v))) - Number(HAN.test(String(y.v))) || collator.compare(String(x.v), String(y.v));
      return c * dir || byCreated(x.a, y.a);
    })
    .map(x => x.a);
}

// 第一次升序、第二次降序、第三次恢复默认
export const nextSort = (cur: SortState | null, k: string): SortState | null =>
  !cur || cur.k !== k ? { k, dir: 1 } : cur.dir === 1 ? { k, dir: -1 } : null;
