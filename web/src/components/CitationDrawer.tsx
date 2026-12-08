import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { ApiError } from '../api';
import type { DashboardSession } from '../api';
import type { Citation, DocumentPage, RemoteState } from '../types';
import { StatusPanel } from './StatusPanel';

interface CitationDrawerProps {
  session: DashboardSession; citation: Citation; trigger: HTMLElement;
  onClose: () => void; onUnauthorized: () => Promise<void>; onUnavailable: (docId: string) => void;
}
class SourceChanged extends ApiError {
  constructor() { super('response', 'This source changed since the answer. Ask again for a current citation.'); }
}

export default function CitationDrawer({ session, citation, trigger, onClose, onUnauthorized, onUnavailable }: CitationDrawerProps): ReactNode {
  const id = useId();
  const [container] = useState(() => { const node = document.createElement('div'); node.className = 'citation-portal'; return node; });
  const [source, setSource] = useState<RemoteState<DocumentPage>>({ status: 'loading' });
  const [pdf, setPdf] = useState<string | null>(null);
  const [pdfPending, setPdfPending] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const panel = useRef<HTMLElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const pageRequest = useRef<AbortController | null>(null);
  const pdfRequest = useRef<AbortController | null>(null);
  const pdfUrl = useRef<string | null>(null);
  const sequence = useRef(0);

  const revokePdf = useCallback((): void => {
    if (pdfUrl.current !== null) { URL.revokeObjectURL(pdfUrl.current); pdfUrl.current = null; }
  }, []);
  const report = useCallback((failure: unknown): string => {
    if (failure instanceof SourceChanged) return failure.message;
    if (failure instanceof ApiError && failure.status === 401) void onUnauthorized();
    if (failure instanceof ApiError && failure.status === 404) {
      onUnavailable(citation.doc_id);
      return 'Source unavailable in this session. It may have been hidden or deleted. Ask again.';
    }
    return failure instanceof ApiError ? failure.message : 'The source could not be loaded. Try again.';
  }, [citation.doc_id, onUnauthorized, onUnavailable]);
  const readCurrent = useCallback(async (signal: AbortSignal): Promise<DocumentPage> => {
    const page = await session.page(citation.doc_id, citation.page, signal);
    if (page.document_version !== citation.document_version) { onUnavailable(citation.doc_id); throw new SourceChanged(); }
    return page;
  }, [citation, session, onUnavailable]);

  const reload = useCallback(async (): Promise<void> => {
    closeButton.current?.focus();
    pageRequest.current?.abort(); pdfRequest.current?.abort(); revokePdf(); setPdf(null); setPdfError(null); setPdfPending(false);
    const controller = new AbortController(); pageRequest.current = controller; const current = ++sequence.current;
    setSource({ status: 'loading' });
    try {
      const page = await readCurrent(controller.signal);
      if (current === sequence.current && !controller.signal.aborted && !session.signal.aborted) setSource({ status: 'ready', data: page });
    } catch (failure: unknown) {
      if (current === sequence.current && !controller.signal.aborted && !session.signal.aborted) setSource({ status: 'error', message: report(failure) });
    }
  }, [session, readCurrent, report, revokePdf]);

  useEffect(() => {
    document.body.append(container);
    const previous = new Map<Element, string | null>();
    for (const sibling of Array.from(document.body.children)) {
      if (sibling !== container) { previous.set(sibling, sibling.getAttribute('inert')); sibling.setAttribute('inert', ''); }
    }
    const focusable = (): HTMLElement[] => panel.current ? Array.from(panel.current.querySelectorAll<HTMLElement>('button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"], iframe'))
      .filter((element) => !element.closest('[hidden], [inert]')) : [];
    const keydown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); return; }
      if (event.key !== 'Tab') return;
      const elements = focusable(); const first = elements[0]; const last = elements.at(-1);
      if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    const focusin = (event: FocusEvent): void => {
      if (!(event.target instanceof Node) || !panel.current?.contains(event.target)) closeButton.current?.focus();
    };
    document.addEventListener('keydown', keydown, true); document.addEventListener('focusin', focusin);
    closeButton.current?.focus();
    return () => {
      document.removeEventListener('keydown', keydown, true); document.removeEventListener('focusin', focusin);
      for (const [element, attribute] of previous) { if (attribute === null) element.removeAttribute('inert'); else element.setAttribute('inert', attribute); }
      container.remove();
      if (trigger.isConnected && !trigger.closest('[inert]')) trigger.focus();
      else {
        const main = document.getElementById('main');
        if (main) { const old = main.getAttribute('tabindex'); main.setAttribute('tabindex', '-1'); main.focus(); if (old === null) main.removeAttribute('tabindex'); else main.setAttribute('tabindex', old); }
      }
    };
  }, [container, onClose, trigger]);

  useEffect(() => {
    void reload();
    const clear = (): void => { pageRequest.current?.abort(); pdfRequest.current?.abort(); sequence.current++; revokePdf(); setPdf(null); setSource({ status: 'idle' }); };
    const visible = (): void => { if (document.visibilityState === 'visible' && !session.signal.aborted) void reload(); };
    session.signal.addEventListener('abort', clear, { once: true }); document.addEventListener('visibilitychange', visible);
    return () => { pageRequest.current?.abort(); pdfRequest.current?.abort(); revokePdf(); session.signal.removeEventListener('abort', clear); document.removeEventListener('visibilitychange', visible); };
  }, [reload, revokePdf, session]);

  const openPdf = async (): Promise<void> => {
    closeButton.current?.focus();
    pdfRequest.current?.abort(); revokePdf(); setPdf(null); setPdfError(null); setPdfPending(true);
    const controller = new AbortController(); pdfRequest.current = controller; const current = sequence.current;
    try {
      await readCurrent(controller.signal);
      const blob = await session.pdf(citation.doc_id, controller.signal);
      const currentPage = await readCurrent(controller.signal);
      if (controller.signal.aborted || session.signal.aborted || current !== sequence.current) return;
      const url = URL.createObjectURL(blob); pdfUrl.current = url; setSource({ status: 'ready', data: currentPage }); setPdf(`${url}#page=${String(citation.page)}`);
    } catch (failure: unknown) {
      if (controller.signal.aborted || session.signal.aborted || current !== sequence.current) return;
      const message = report(failure); setPdfError(message);
      if (failure instanceof SourceChanged || (failure instanceof ApiError && (failure.status === 404 || failure.status === 401))) setSource({ status: 'error', message });
    } finally { if (!controller.signal.aborted && !session.signal.aborted && current === sequence.current) setPdfPending(false); }
  };

  return createPortal(<div className="citation-backdrop"><aside ref={panel} className="citation-drawer" role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} aria-busy={source.status === 'loading' || pdfPending} tabIndex={-1}>
    <div className="section-heading"><h2 id={`${id}-title`}>Authorized source</h2><button ref={closeButton} type="button" className="text-button" onClick={onClose}>Close source</button></div>
    {source.status === 'loading' ? <StatusPanel kind="loading" title="Checking source access…" />
      : source.status === 'error' ? <StatusPanel kind="error" title={source.message} action={{ label: 'Recheck source', onClick: () => { void reload(); } }} />
        : source.status === 'ready' && <><h3>{source.data.title}</h3><p className="source-metadata">{source.data.provenance === 'synthetic' ? 'Synthetic · demo source' : source.data.provenance === 'manual' ? 'Manual source' : 'Official source'} · version {source.data.document_version} · physical page {source.data.page}</p>
          <div className="source-text" aria-label="Authorized page text">{source.data.text}</div>
          <div className="action-row"><button type="button" className="primary-button" disabled={pdfPending} onClick={() => { void openPdf(); }}>{pdfPending ? 'Checking private PDF…' : 'Open private PDF'}</button>
            <button type="button" className="text-button" onClick={() => { void reload(); }}>Recheck source</button></div>
          <p className="field-note">The private PDF is fetched with your session and rechecked against this document version. No public source URL is used.</p>
        </>}
    {pdfError && source.status !== 'error' && <StatusPanel kind="error" title={pdfError} />}
    {pdf !== null && <iframe className="private-pdf" title={`Private PDF, physical page ${String(citation.page)}`} src={pdf} />}
  </aside></div>, container);
}
