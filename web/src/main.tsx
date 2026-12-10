import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { BoardProvider } from './state/board';
import { LangProvider } from './state/lang';
import { ToastProvider } from './state/toast';
import './styles.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <LangProvider>
      <ToastProvider>
        <BoardProvider>
          <App />
        </BoardProvider>
      </ToastProvider>
    </LangProvider>
  </StrictMode>,
);
