import { createContext, use, useCallback, useRef, useState, type ReactNode } from 'react';

const ToastContext = createContext<((msg: string) => void) | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  // 函数本身不变：显示 / 隐藏提示时，用到 useToast 的组件（整个看板）不用跟着重新渲染
  const toast = useCallback((m: string) => {
    setMsg(m);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setMsg(''), 2600);
  }, []);
  return (
    <ToastContext value={toast}>
      {children}
      <div className="toast" id="toast" hidden={!msg}>{msg}</div>
    </ToastContext>
  );
}

export function useToast(): (msg: string) => void {
  const v = use(ToastContext);
  if (!v) throw new Error('useToast 必须在 ToastProvider 里用');
  return v;
}
