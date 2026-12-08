import { lazy, Suspense, useState } from 'react';
import type { ReactNode } from 'react';
import type ChatPanel from './components/ChatPanel';
import { dashboardSession } from './api';
import type { PublicPrincipal } from './types';
import { useAuth } from './auth';
import { AuthPanel } from './components/AuthPanel';
import { StatusPanel, ViewBoundary } from './components/StatusPanel';
import { AttendanceSimulator } from './components/AttendanceSimulator';
import { SchedulePanel } from './components/SchedulePanel';

interface DashboardProps { principal: PublicPrincipal; onUnauthorized: () => Promise<void> }
const loadChat = (): ReturnType<typeof lazy<typeof ChatPanel>> => lazy(() => import('./components/ChatPanel'));
function CitedWorkspace({ principal, onUnauthorized }: DashboardProps): ReactNode {
  const [open, setOpen] = useState(false);
  const [ChatView, setChatView] = useState(loadChat);
  if (!open) return <div className="dashboard-entry"><button type="button" className="primary-button" onClick={() => { setOpen(true); }}>Open cited chat <span aria-hidden="true">↗</span></button></div>;
  return <div className="chat-shell"><div className="section-heading"><h2>Cited campus questions</h2><button type="button" className="text-button" onClick={() => { setOpen(false); }}>Close chat</button></div>
    <ViewBoundary onRetry={() => { setChatView(loadChat()); }}><Suspense fallback={<StatusPanel kind="loading" title="Loading cited chat…" />}>
      <ChatView session={dashboardSession(principal)} onUnauthorized={onUnauthorized} />
    </Suspense></ViewBoundary>
  </div>;
}
function Dashboard({ principal, onUnauthorized }: DashboardProps): ReactNode {
  const [open, setOpen] = useState(false);
  if (!open) return <div className="dashboard-entry"><button type="button" className="primary-button" onClick={() => { setOpen(true); }}>Open attendance &amp; schedule <span aria-hidden="true">↗</span></button></div>;
  const session = dashboardSession(principal);
  return <div className="dashboard-shell"><div className="section-heading"><h2>Your campus dashboard</h2><button type="button" className="text-button" onClick={() => { setOpen(false); }}>Close dashboard</button></div>
    <AttendanceSimulator session={session} onUnauthorized={onUnauthorized} />
    <SchedulePanel session={session} principal={principal} onUnauthorized={onUnauthorized} />
  </div>;
}

export default function App(): ReactNode {
  const auth = useAuth();
  const capabilities = auth.capabilities;
  return <>
    <a className="skip-link" href="#main">Skip to content</a>
    <header className="site-header"><a className="brand" href="/" aria-label="UniPulse home"><span className="brand-mark" aria-hidden="true">u.</span>UniPulse<span className="brand-campus">CAMPUS WORKSPACE</span></a><span className="header-note">A little clarity for campus life.</span></header>
    <main id="main" tabIndex={-1}><div className="page-shell">
      <section className="intro" aria-labelledby="page-title"><p className="eyebrow">CAMPUS, AT YOUR PACE</p><h1 id="page-title">Your campus.<br /><span>A clearer picture.</span></h1><p className="intro-copy">One place to begin your campus day. Start a private session or verify your staff access.</p><div className="intro-footnote"><span className="index-number">01 /</span><p>Your access follows your verified session.<br />Your attendance belongs to you.</p></div></section>
      <div className="workspace"><AuthPanel /><section className="service-panel" aria-labelledby="service-title"><div className="section-heading"><h2 id="service-title">Connection &amp; services</h2><span className="small-label">LIVE STATUS</span></div>
        {auth.state.status !== 'signed-in' ? <StatusPanel kind="empty" title="Sign in to check services.">Service availability is checked only after your session is verified.</StatusPanel>
          : capabilities.status === 'ready' ? <><dl className="service-list"><div><dt>Local search model</dt><dd><span className={capabilities.data.local_model_ready ? 'state-dot ready' : 'state-dot'} />{capabilities.data.local_model_ready ? 'Ready' : 'Unavailable'}</dd></div><div><dt>Answer mode</dt><dd>{capabilities.data.rag_mode === 'extractive' ? 'Source excerpts' : 'Live generation configured'}</dd></div><div><dt>Search backend</dt><dd>{capabilities.data.search_backend === 'local' ? 'Local index' : 'Azure configured'}</dd></div><div><dt>Staff login</dt><dd>CR {capabilities.data.cr_login_enabled ? 'enabled' : 'disabled'} · Faculty {capabilities.data.faculty_login_enabled ? 'enabled' : 'disabled'}</dd></div></dl><StatusPanel kind="info" title={capabilities.data.remote_ai_enabled ? 'Remote AI is configured; provider capability is unverified.' : 'Remote AI is disabled.'}>Indexed sources can be synthetic or manual. Availability does not establish official university policy.</StatusPanel>{capabilities.data.degraded_reasons.length > 0 && <StatusPanel kind="info" title="Some configured services are degraded.">Use the available local services; remote availability has not been verified.</StatusPanel>}</>
            : capabilities.status === 'error' ? <StatusPanel kind="error" title={capabilities.message} action={{ label: 'Check services again', onClick: () => { void auth.refreshCapabilities(); } }} />
              : <StatusPanel kind="loading" title="Checking service availability…" />}
      </section></div>
    </div>
    {auth.state.status === 'signed-in' && <Dashboard key={auth.state.principal.subject} principal={auth.state.principal} onUnauthorized={auth.logout} />}
    {auth.state.status === 'signed-in' && <CitedWorkspace key={`chat:${auth.state.principal.subject}`} principal={auth.state.principal} onUnauthorized={auth.logout} />}
    </main>
    <footer className="site-footer"><span>UniPulse</span><span>Private sessions. Scoped access. Clear sources.</span></footer>
  </>;
}
