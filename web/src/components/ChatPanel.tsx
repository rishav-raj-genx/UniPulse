import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode, SubmitEvent } from 'react';
import { ApiError } from '../api';
import type { DashboardSession } from '../api';
import { citationForTag, normalizeQuestion, trimQuestion } from '../types';
import type { Answer, Citation } from '../types';
import type CitationDrawer from './CitationDrawer';
import { StatusPanel, ViewBoundary } from './StatusPanel';

interface ChatPanelProps { session: DashboardSession; onUnauthorized: () => Promise<void> }
interface Turn { id: number; question: string; answer: Answer | null }
interface Selection { citation: Citation; trigger: HTMLElement }
const loadDrawer = (): ReturnType<typeof lazy<typeof CitationDrawer>> => lazy(() => import('./CitationDrawer'));

function answerState(answer: Answer): string {
  if (answer.mode === 'abstained') return 'Abstained · no cited answer available.';
  if (answer.degraded_reason !== null) return answer.mode === 'extractive' ? 'Degraded service · showing cited source excerpts.' : 'Degraded service · showing a cited generated answer.';
  return answer.mode === 'generated' ? `Generated answer · ${answer.provider}.` : 'Source excerpts · no generated policy answer.';
}

export default function ChatPanel({ session, onUnauthorized }: ChatPanelProps): ReactNode {
  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [retryQuestion, setRetryQuestion] = useState<string | null>(null);
  const [retryAt, setRetryAt] = useState<number | null>(null);
  const [clock, setClock] = useState(Date.now);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [Drawer, setDrawer] = useState(loadDrawer);
  const request = useRef<AbortController | null>(null);
  const sequence = useRef(0);
  const turnId = useRef(0);
  const closeDrawer = useCallback((): void => { setSelection(null); }, []);
  const invalidateSource = useCallback((docId: string): void => {
    setTurns((previous) => previous.map((turn) => turn.answer?.citations.some((citation) => citation.doc_id === docId) ? { ...turn, answer: null } : turn));
  }, []);
  const remaining = retryAt === null ? 0 : Math.max(0, Math.ceil((retryAt - clock) / 1000));
  const count = Array.from(trimQuestion(question)).length;

  useEffect(() => {
    const clear = (): void => {
      request.current?.abort(); sequence.current++;
      setTurns([]); setSelection(null); setQuestion(''); setRetryQuestion(null); setError(null); setNotice(null); setPending(false); setRetryAt(null);
    };
    session.signal.addEventListener('abort', clear, { once: true });
    return () => { request.current?.abort(); session.signal.removeEventListener('abort', clear); };
  }, [session]);

  useEffect(() => {
    if (retryAt === null) return;
    const timer = window.setInterval(() => {
      const now = Date.now(); setClock(now); if (now >= retryAt) setRetryAt(null);
    }, 1000);
    return () => { window.clearInterval(timer); };
  }, [retryAt]);

  const send = async (draft: string): Promise<void> => {
    if (pending || (retryAt !== null && Date.now() < retryAt)) return;
    let normalized: string;
    try { normalized = normalizeQuestion(draft); }
    catch { setError('Enter a question of 1–500 Unicode code points after trimming.'); return; }
    request.current?.abort(); const controller = new AbortController(); request.current = controller;
    const current = ++sequence.current; setPending(true); setError(null); setNotice(null); setRetryQuestion(null);
    try {
      const answer = await session.chat(normalized, controller.signal);
      if (current !== sequence.current || controller.signal.aborted || session.signal.aborted) return;
      const id = ++turnId.current;
      setTurns((previous) => [...previous, { id, question: normalized, answer }].slice(-10));
      setQuestion(''); setRetryAt(null);
    } catch (failure: unknown) {
      if (current !== sequence.current || controller.signal.aborted || session.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) { setTurns([]); setSelection(null); await onUnauthorized(); return; }
      setError(failure instanceof ApiError ? failure.message : 'The chat request could not be completed. Try again.');
      setRetryQuestion(normalized);
      if (failure instanceof ApiError && failure.status === 429 && failure.retryAfter !== null) {
        const now = Date.now(); setClock(now); setRetryAt(now + failure.retryAfter * 1000);
      }
    } finally { if (current === sequence.current && !controller.signal.aborted && !session.signal.aborted) setPending(false); }
  };

  const submit = (event: SubmitEvent<HTMLFormElement>): void => { event.preventDefault(); void send(question); };
  const cancel = (): void => { request.current?.abort(); sequence.current++; setPending(false); setNotice('Request cancelled. Your draft is kept.'); };
  const renderAnswer = (answer: Answer): ReactNode => {
    const parts: ReactNode[] = []; let previous = 0;
    for (const match of answer.text.matchAll(/\[([A-Z0-9_-]{1,64}):p\.([1-9][0-9]{0,2})\]/g)) {
      const offset = match.index;
      if (offset > previous) parts.push(answer.text.slice(previous, offset));
      const tag = match[0]; const citation = citationForTag(tag, answer.citations);
      parts.push(<span key={offset} className="literal-citation"><span>{tag}</span>{citation && <button type="button" className="citation-button" aria-label={`View source ${citation.doc_id}, page ${String(citation.page)}`} onClick={(event) => { setSelection({ citation, trigger: event.currentTarget }); }}>View source</button>}</span>);
      previous = offset + tag.length;
    }
    parts.push(answer.text.slice(previous)); return parts;
  };

  return <section className="surface dashboard-card chat-panel" aria-labelledby="chat-title">
    <p className="section-label">INDEXED SOURCES</p><h2 id="chat-title">Ask, with the source in view.</h2>
    <p className="muted">Answers use sources available to your verified session. Citations show evidence membership; they do not prove a claim is correct or officially approved.</p>
    <form onSubmit={submit} noValidate><label htmlFor="campus-question">Your question</label>
      <textarea id="campus-question" value={question} onChange={(event) => { setQuestion(event.target.value); }} disabled={pending} aria-describedby="question-count" rows={4} />
      <p id="question-count" className="field-note" aria-live="polite">{count}/500 Unicode code points · leading and trailing whitespace is trimmed.</p>
      <div className="action-row"><button type="submit" className="primary-button" disabled={pending || remaining > 0}>Send question</button>{pending && <button type="button" className="text-button" onClick={cancel}>Cancel request</button>}</div>
    </form>
    {pending && <StatusPanel kind="loading" title="Waiting for a cited answer…" />}
    {notice && <StatusPanel kind="info" title={notice} />}
    {error && <StatusPanel kind="error" title={error} {...(retryQuestion === null ? {} : { action: { label: 'Retry last question', onClick: () => { void send(retryQuestion); }, disabled: pending || remaining > 0 } })}>
      {remaining > 0 && <p role="timer">Retry available in {remaining} {remaining === 1 ? 'second' : 'seconds'}.</p>}
    </StatusPanel>}
    {turns.length === 0 && !pending && <StatusPanel kind="empty" title="No answers in this session yet.">Questions are sent only when you choose Send. The latest ten answers stay in memory until this view or session closes.</StatusPanel>}
    <ol className="chat-history" aria-label="Recent questions and answers">{turns.map((turn) => <li key={turn.id}><article aria-label={`Answer to ${turn.question}`}>
      <h3>{turn.question}</h3>{turn.answer === null ? <StatusPanel kind="info" title="This answer's source changed or is unavailable. Ask again." /> : <>
        <p className="answer-mode">{answerState(turn.answer)}</p><div className="answer-text">{renderAnswer(turn.answer)}</div>
        {turn.answer.cache_hit && <p className="field-note">Reused from the session-scoped response cache. This is not fresh official verification.</p>}
      </>}
    </article></li>)}</ol>
    {selection && <div className="source-view"><button type="button" className="text-button" onClick={() => { closeDrawer(); if (selection.trigger.isConnected) selection.trigger.focus(); }}>Cancel source opening</button>
      <ViewBoundary onRetry={() => { setDrawer(loadDrawer()); }}><Suspense fallback={<StatusPanel kind="loading" title="Loading source view…" />}>
        <Drawer key={`${selection.citation.doc_id}:${String(selection.citation.page)}:${String(selection.citation.document_version)}`} session={session} citation={selection.citation} trigger={selection.trigger} onClose={closeDrawer} onUnauthorized={onUnauthorized} onUnavailable={invalidateSource} />
      </Suspense></ViewBoundary>
    </div>}
  </section>;
}
