import { useEffect, useRef, type ReactNode } from 'react';
import { Icon, type IconName } from './Icon';

export function Badge({ children, tone = 'green' }: { children: ReactNode; tone?: 'green' | 'orange' | 'neutral' | 'red' }) { return <span className={`badge badge-${tone}`}><span className="badge-dot" />{children}</span>; }
export function ErrorBox({ message, onRetry }: { message?: string | null; onRetry?: () => void }) { return message ? <div className="error-box" role="alert"><Icon name="help" /><div>{message}{onRetry && <button className="text-button" onClick={onRetry}>重新加载</button>}</div></div> : null; }
export function EmptyState({ icon = 'receipt', title, children, action }: { icon?: IconName; title: string; children: ReactNode; action?: ReactNode }) { return <div className="empty-state"><span className="empty-icon"><Icon name={icon} size={30} /></span><h3>{title}</h3><p>{children}</p>{action}</div>; }
export function Loading({ text = '正在读取本店数据…' }: { text?: string }) { return <div className="loading" role="status"><span className="spinner" />{text}</div>; }
export function Drawer({ title, eyebrow, children, onClose, wide = false }: { title: string; eyebrow?: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  const panel = useRef<HTMLDivElement>(null);
  const closeAction = useRef(onClose);
  closeAction.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    (panel.current?.querySelector<HTMLElement>('button') ?? panel.current)?.focus();
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeAction.current();
      if (event.key === 'Tab') {
        const items = panel.current?.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input, textarea, select, [tabindex="0"]');
        if (!items?.length) return;
        const first = items[0], last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.body.style.overflow = previous; document.removeEventListener('keydown', onKey); before?.focus(); };
  }, []);
  return <div className="drawer-backdrop" onClick={onClose}><div className={`drawer ${wide ? 'drawer-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={panel} onClick={event => event.stopPropagation()}><header className="drawer-header"><div>{eyebrow && <span className="eyebrow">{eyebrow}</span>}<h2>{title}</h2></div><button className="icon-button" aria-label="关闭抽屉" onClick={onClose}><Icon name="close" /></button></header><div className="drawer-body">{children}</div></div></div>;
}
