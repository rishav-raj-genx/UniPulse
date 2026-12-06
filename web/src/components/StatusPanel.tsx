import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';

interface StatusPanelProps {
  kind: 'loading' | 'empty' | 'error' | 'info';
  title: string;
  children?: ReactNode;
  action?: { label: string; onClick: () => void };
}

export function StatusPanel({ kind, title, children, action }: StatusPanelProps): ReactNode {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => { if (kind === 'error') panel.current?.focus(); }, [kind, title]);
  return <div ref={panel} className={`status-panel status-${kind}`} role={kind === 'error' ? 'alert' : 'status'} aria-live={kind === 'error' ? 'assertive' : 'polite'} tabIndex={kind === 'error' ? -1 : undefined}>
    <p className="status-title">{title}</p>
    {children && <div className="status-body">{children}</div>}
    {action && <button className="text-button" type="button" onClick={action.onClick}>{action.label}</button>}
  </div>;
}
