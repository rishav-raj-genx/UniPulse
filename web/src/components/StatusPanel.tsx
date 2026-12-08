import { Component, useEffect, useRef } from 'react';
import type { ReactNode } from 'react';

interface StatusPanelProps {
  kind: 'loading' | 'empty' | 'error' | 'info';
  title: string;
  children?: ReactNode;
  action?: { label: string; onClick: () => void; disabled?: boolean };
}

export function StatusPanel({ kind, title, children, action }: StatusPanelProps): ReactNode {
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => { if (kind === 'error') panel.current?.focus(); }, [kind, title]);
  return <div ref={panel} className={`status-panel status-${kind}`} role={kind === 'error' ? 'alert' : 'status'} aria-live={kind === 'error' ? 'assertive' : 'polite'} tabIndex={kind === 'error' ? -1 : undefined}>
    <p className="status-title">{title}</p>
    {children && <div className="status-body">{children}</div>}
    {action && <button className="text-button" type="button" disabled={action.disabled ?? false} onClick={action.onClick}>{action.label}</button>}
  </div>;
}

interface ViewBoundaryProps { children: ReactNode; onRetry: () => void }
interface ViewBoundaryState { failed: boolean }

export class ViewBoundary extends Component<ViewBoundaryProps, ViewBoundaryState> {
  state: ViewBoundaryState = { failed: false };
  static getDerivedStateFromError(): ViewBoundaryState { return { failed: true }; }
  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return <StatusPanel kind="error" title="This view could not be loaded." action={{ label: 'Try loading again', onClick: () => {
      this.props.onRetry(); this.setState({ failed: false });
    } }}>Your session is unchanged. Try loading the view again.</StatusPanel>;
  }
}
