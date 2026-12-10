import type { KeyboardEvent } from 'react';

// 回车 / 空格打开。必须 preventDefault：否则这次按键会落到弹窗里刚获得焦点的按钮上，把弹窗又关掉
export function activate(e: KeyboardEvent, fn: () => void) {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(); }
}
