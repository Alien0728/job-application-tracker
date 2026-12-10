import { createContext, use, useEffect, useMemo, useState, type ReactNode } from 'react';
import { initialLang, localeOf, translate, type Lang, type T } from '../lib/i18n';

interface LangContextValue {
  lang: Lang;
  locale: string;
  t: T;
  setLang: (lang: Lang) => void;
}
const LangContext = createContext<LangContextValue | null>(null);

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);
  // 只在换语言时换一个新的 value：t 跟着语言变，其他时候用到 useLang 的组件不会被连带重新渲染
  const value = useMemo<LangContextValue>(() => ({
    lang,
    locale: localeOf(lang),
    t: (key, vars) => translate(lang, key, vars),
    setLang: next => {
      setLangState(next);
      try { localStorage.setItem('jt-lang', next); } catch { /* 记不住也没关系 */ }
    },
  }), [lang]);
  // <html lang> 和标签页标题是页面外的东西，只能在 effect 里同步
  useEffect(() => {
    document.documentElement.lang = lang === 'en' ? 'en' : 'zh-CN';
    document.title = translate(lang, 'app.title');
  }, [lang]);
  return <LangContext value={value}>{children}</LangContext>;
}

export function useLang(): LangContextValue {
  const v = use(LangContext);
  if (!v) throw new Error('useLang 必须在 LangProvider 里用');
  return v;
}
