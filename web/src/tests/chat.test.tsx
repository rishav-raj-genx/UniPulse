import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ReactNode } from 'react';
import App from '../App';
import { ApiClient } from '../api';
import { AuthProvider, SESSION_KEY } from '../auth';
import { ABSTENTION } from '../types';
import type { Answer, Capabilities, Citation, DocumentPage, PublicPrincipal, Role } from '../types';
import { ViewBoundary } from '../components/StatusPanel';

const principal: PublicPrincipal = { subject: '00000000-0000-4000-8000-000000000001', role: 'student', branch: 'CSE_AIML', semester: 3, expires_at: '2099-12-07T12:00:00Z' };
const capabilities: Capabilities = { protocols: ['rest-v1'], calculation_version: 1, citation_rule_version: 2, rag_mode: 'extractive', search_backend: 'local', local_model_ready: true, remote_ai_enabled: false, remote_capability_verified: false, cr_login_enabled: true, faculty_login_enabled: true, degraded_reasons: [] };
const citation: Citation = { doc_id: 'SYNTHETIC', page: 2, chunk_id: 'CHUNK_A', document_version: 1, title: 'Synthetic circular', excerpt: 'Synthetic laboratory target is 75%.' };
const answer: Answer = { text: 'Synthetic laboratory target is 75%. [SYNTHETIC:p.2]', citations: [citation], mode: 'extractive', provider: null, model: null, cache_hit: false, corpus_generation: 1, degraded_reason: null, trace_id: 'a'.repeat(32) };
const source: DocumentPage = { doc_id: 'SYNTHETIC', page: 2, document_version: 1, title: 'Synthetic circular', text: 'Synthetic laboratory target is 75%.', provenance: 'synthetic', source_url: 'https://public.example/never-follow', pdf_endpoint: '/api/v1/documents/SYNTHETIC/file' };
const token = 'chat.synthetic.signature';
const json = (body: unknown, status = 200, headers: Record<string, string> = {}): Response => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const fail = (status: number, code = 'request_failed', seconds?: string): Response => json({ error: { code, message: 'PRIVATE_CANARY', trace_id: 'a'.repeat(32) } }, status, seconds === undefined ? {} : { 'Retry-After': seconds });
interface RequestContext { url: URL; options: RequestInit | undefined; body: unknown }
type Handler = (context: RequestContext) => Response | Promise<Response> | undefined;
type Transport = ReturnType<typeof vi.fn<typeof fetch>>;
const createUrl = vi.fn<(blob: Blob) => string>().mockReturnValue('blob:private-unit');
const revokeUrl = vi.fn<(url: string) => void>();
const URLBase = URL;
beforeEach(() => {
  vi.stubGlobal('URL', class extends URLBase {
    static createObjectURL(blob: Blob | MediaSource): string { if (!(blob instanceof Blob)) throw new Error('Expected Blob'); return createUrl(blob); }
    static revokeObjectURL(url: string): void { revokeUrl(url); }
  });
});
function mount(handler?: Handler, role: Role = 'student'): Transport {
  const transport = vi.fn<typeof fetch>().mockImplementation((input: RequestInfo | URL, options?: RequestInit) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url);
    const body: unknown = typeof options?.body === 'string' ? JSON.parse(options.body) : null;
    const custom = handler?.({ url, options, body }); if (custom) return Promise.resolve(custom);
    if (url.pathname.endsWith('/auth/me')) return Promise.resolve(json({ ...principal, role }));
    if (url.pathname.endsWith('/auth/logout')) return Promise.resolve(new Response(null, { status: 204 }));
    if (url.pathname.endsWith('/capabilities')) return Promise.resolve(json(capabilities));
    if (url.pathname === '/api/v1/chat') return Promise.resolve(json(answer));
    if (url.pathname.includes('/pages/')) return Promise.resolve(json(source));
    if (url.pathname.endsWith('/file')) return Promise.resolve(new Response('%PDF-1.7\nsynthetic test bytes', { headers: { 'Content-Type': 'application/pdf' } }));
    return Promise.reject(new Error('Unexpected fixture request'));
  });
  sessionStorage.setItem(SESSION_KEY, token);
  render(<AuthProvider api={new ApiClient('https://api.example.test', transport)}><App /></AuthProvider>);
  return transport;
}
async function openChat(): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name: /Open cited chat/ }));
  await screen.findByRole('button', { name: 'Send question' });
}
async function ask(question = 'What is the synthetic target?'): Promise<void> {
  fireEvent.change(screen.getByRole('textbox', { name: 'Your question' }), { target: { value: question } });
  await userEvent.click(screen.getByRole('button', { name: 'Send question' }));
}
async function openSource(): Promise<HTMLElement> {
  const trigger = await screen.findByRole('button', { name: 'View source SYNTHETIC, page 2' });
  await userEvent.click(trigger); await screen.findByRole('dialog', { name: 'Authorized source' }); return trigger;
}
function calls(transport: Transport, path: string): RequestInit[] {
  return transport.mock.calls.flatMap(([url, options]) => typeof url === 'string' && url.endsWith(path) && options ? [options] : []);
}
function deferred(): { promise: Promise<Response>; resolve: (response: Response) => void } {
  let resolve: (response: Response) => void = () => { throw new Error('Uninitialized response'); };
  const promise = new Promise<Response>((done) => { resolve = done; }); return { promise, resolve };
}
async function settle(pending: ReturnType<typeof deferred>, response: Response): Promise<void> {
  await act(async () => { pending.resolve(response); await pending.promise; });
}

describe('cited chat lifecycle', () => {
  it('makes no chat/provider request on page load or when opening an empty chat view', async () => {
    const transport = mount(); await screen.findByRole('button', { name: /Open cited chat/ }); expect(transport).toHaveBeenCalledTimes(2);
    await openChat(); expect(calls(transport, '/chat')).toHaveLength(0); expect(screen.getByText('No answers in this session yet.')).toBeVisible();
  });
  it('sends only trimmed question, renders literal tags and uses typed source buttons', async () => {
    const transport = mount(); await openChat(); await ask('  What is the target?  ');
    expect(await screen.findByText('[SYNTHETIC:p.2]')).toBeVisible(); expect(screen.getByText('Source excerpts · no generated policy answer.')).toBeVisible();
    expect(calls(transport, '/chat')[0]?.body).toBe(JSON.stringify({ question: 'What is the target?' })); expect(calls(transport, '/pages/2')).toHaveLength(0);
    expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveValue('');
  });
  it('shows the exact whole-answer abstention with a distinct operational state', async () => {
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, mode: 'abstained', text: ABSTENTION, citations: [] }) : undefined);
    await openChat(); await ask(); expect(await screen.findByText(ABSTENTION)).toBeVisible(); expect(screen.getByText(/Abstained ·/)).toBeVisible(); expect(screen.queryByRole('button', { name: /View source/ })).not.toBeInTheDocument();
  });
  it.each(['[HIDDEN:p.2]', '[SYNTHETIC:p.0]', '[SYNTHETIC:p.02]', '[SYNTHETIC:p.3]'])('rejects invalid/unmatched tag %s without rendering a false source action', async (tag: string) => {
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, text: `Unsupported answer. ${tag}` }) : undefined);
    await openChat(); await ask(); expect(await screen.findByRole('alert')).toHaveTextContent('invalid response');
    expect(screen.queryByText(/Unsupported answer/)).not.toBeInTheDocument(); expect(screen.queryByRole('button', { name: /View source/ })).not.toBeInTheDocument();
  });
  it('renders multiple exact citations as separate actions', async () => {
    const second = { ...citation, doc_id: 'SECOND', page: 3, chunk_id: 'CHUNK_B' };
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, text: 'Synthetic statement. [SYNTHETIC:p.2] [SECOND:p.3]', citations: [citation, second] }) : undefined);
    await openChat(); await ask(); await screen.findByRole('button', { name: 'View source SECOND, page 3' });
    expect(screen.getByRole('button', { name: 'View source SYNTHETIC, page 2' })).toBeVisible(); expect(screen.getByText('[SECOND:p.3]')).toBeVisible();
  });
  it('renders hostile question/provider text as inert text', async () => {
    const hostile = '<img src=x onerror="alert(1)">';
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, text: `${hostile} Synthetic source. [SYNTHETIC:p.2]` }) : undefined);
    await openChat(); await ask(hostile); await screen.findByRole('button', { name: /View source/ });
    expect(screen.getByRole('heading', { name: hostile })).toBeVisible(); expect(document.querySelector('img')).toBeNull(); expect(document.querySelector('script[src="x"]')).toBeNull();
  });
  it('shows degraded and cached states without implying fresh official verification', async () => {
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, degraded_reason: 'PROVIDER_TIMEOUT', cache_hit: true }) : undefined);
    await openChat(); await ask(); expect(await screen.findByText('Degraded service · showing cited source excerpts.')).toBeVisible();
    expect(screen.getByText(/not fresh official verification/)).toBeVisible();
  });
  it('identifies the actual generated provider', async () => {
    mount(({ url }) => url.pathname.endsWith('/chat') ? json({ ...answer, mode: 'generated', provider: 'groq', model: 'verified-model' }) : undefined);
    await openChat(); await ask(); expect(await screen.findByText('Generated answer · groq.')).toBeVisible();
  });
  it('accepts500 emoji, rejects501, and reports code points instead of UTF16 length', async () => {
    const transport = mount(); await openChat(); fireEvent.change(screen.getByRole('textbox'), { target: { value: ` \n${'😀'.repeat(500)} ` } });
    expect(screen.getByText(/500\/500 Unicode/)).toBeVisible(); await userEvent.click(screen.getByRole('button', { name: 'Send question' })); await screen.findByRole('button', { name: /View source/ });
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '😀'.repeat(501) } }); expect(screen.getByText(/501\/500 Unicode/)).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Send question' })); expect(await screen.findByRole('alert')).toHaveTextContent('1–500'); expect(calls(transport, '/chat')).toHaveLength(1);
  });
  it('rejects blank questions without invoking the backend', async () => {
    const transport = mount(); await openChat(); await ask(' \n\u0085 '); expect(await screen.findByRole('alert')).toHaveTextContent('1–500'); expect(calls(transport, '/chat')).toHaveLength(0);
  });
  it('bounds successful history to ten in memory and clears it when closed/reopened', async () => {
    const transport = mount(); await openChat();
    for (let index = 0; index < 11; index++) { await ask(`Question ${String(index)}`); await screen.findByRole('heading', { name: `Question ${String(index)}` }); }
    const history = screen.getByRole('list', { name: 'Recent questions and answers' }); expect(within(history).getAllByRole('article')).toHaveLength(10);
    expect(screen.queryByRole('heading', { name: 'Question 0' })).not.toBeInTheDocument(); expect(sessionStorage.length).toBe(1); expect(localStorage.length).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'Close chat' })); await openChat(); expect(screen.getByText('No answers in this session yet.')).toBeVisible(); expect(calls(transport, '/chat')).toHaveLength(11);
  });
  it('allows cancellation and ignores a late response even when fetch ignores abort', async () => {
    const pending = deferred(); const transport = mount(({ url }) => url.pathname.endsWith('/chat') ? pending.promise : undefined);
    await openChat(); await ask(); const request = calls(transport, '/chat')[0]; expect(screen.getByText('Waiting for a cited answer…')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Cancel request' })); expect(request?.signal?.aborted).toBe(true); await settle(pending, json(answer));
    expect(screen.queryByRole('button', { name: /View source/ })).not.toBeInTheDocument(); expect(screen.getByRole('textbox')).toHaveValue('What is the synthetic target?');
  });
  it('clears and aborts chat when the real auth context switches roles', async () => {
    const pending = deferred(); const transport = mount(({ url }) => url.pathname.endsWith('/chat') ? pending.promise : undefined);
    await openChat(); await ask(); await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(calls(transport, '/chat')[0]?.signal?.aborted).toBe(true); await settle(pending, json(answer));
    expect(screen.queryByText('Synthetic laboratory target is 75%.')).not.toBeInTheDocument(); expect(screen.queryByRole('textbox', { name: 'Your question' })).not.toBeInTheDocument();
  });
  it.each([['provider', 503, 'PROVIDER_UNAVAILABLE'], ['service', 503, 'request_failed']])('shows %s503 without fake local answers and retries only explicitly', async (_label: string, status: number, code: string) => {
    let attempt = 0; const transport = mount(({ url }) => url.pathname.endsWith('/chat') && attempt++ === 0 ? fail(status, code) : undefined);
    await openChat(); await ask(); const error = await screen.findByRole('alert'); expect(error).not.toHaveTextContent('PRIVATE_CANARY');
    expect(error).toHaveTextContent(code === 'PROVIDER_UNAVAILABLE' ? 'answer provider is unavailable' : 'service is temporarily unavailable'); expect(screen.queryByRole('button', { name: /View source/ })).not.toBeInTheDocument();
    expect(calls(transport, '/chat')).toHaveLength(1); await userEvent.click(screen.getByRole('button', { name: 'Retry last question' })); await screen.findByRole('button', { name: /View source/ }); expect(calls(transport, '/chat')).toHaveLength(2);
  });
  it('shows a sanitized network failure and preserves the retry question', async () => {
    const transport = mount(({ url }) => url.pathname.endsWith('/chat') ? Promise.reject(new Error('PRIVATE_PROVIDER_URL')) : undefined);
    await openChat(); await ask(); expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach'); expect(document.body).not.toHaveTextContent('PRIVATE_PROVIDER_URL'); expect(calls(transport, '/chat')).toHaveLength(1);
  });
  it('counts down the actual RetryAfter interval without automatically resending', async () => {
    const transport = mount(({ url }) => url.pathname.endsWith('/chat') ? fail(429, 'rate_limited', '2') : undefined);
    await openChat(); vi.useFakeTimers(); fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Question' } }); fireEvent.click(screen.getByRole('button', { name: 'Send question' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(0); }); expect(screen.getByRole('timer')).toHaveTextContent('2 seconds'); expect(screen.getByRole('button', { name: 'Retry last question' })).toBeDisabled();
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); }); expect(screen.getByRole('timer')).toHaveTextContent('1 second');
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); }); expect(screen.getByRole('button', { name: 'Retry last question' })).toBeEnabled(); expect(calls(transport, '/chat')).toHaveLength(1);
  });
  it('clears private history on a chat401', async () => {
    let attempt = 0; mount(({ url }) => url.pathname.endsWith('/chat') && attempt++ > 0 ? fail(401) : undefined);
    await openChat(); await ask(); await screen.findByRole('button', { name: /View source/ }); await ask('Another question');
    await screen.findByRole('button', { name: /Start a student session/ }); expect(screen.queryByRole('list', { name: 'Recent questions and answers' })).not.toBeInTheDocument(); expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });
});

describe('authorized citation drawer', () => {
  it('fetches the authorized physical page, displays metadata/text safely and never follows source_url', async () => {
    const transport = mount(({ url }) => url.pathname.includes('/pages/') ? json({ ...source, text: '<img src=x onerror=alert(1)> Synthetic source text.' }) : undefined);
    await openChat(); await ask(); await openSource(); const dialog = screen.getByRole('dialog');
    expect(await within(dialog).findByText('Synthetic circular')).toBeVisible(); expect(within(dialog).getByText(/Synthetic · demo source · version 1 · physical page 2/)).toBeVisible();
    expect(within(dialog).getByText('<img src=x onerror=alert(1)> Synthetic source text.')).toBeVisible(); expect(dialog.querySelector('img')).toBeNull();
    expect(calls(transport, '/pages/2')).toHaveLength(1); expect(transport.mock.calls.some(([url]) => url === 'https://public.example/never-follow')).toBe(false);
  });
  it('makes the background inert, traps Tab/ShiftTab, closes with Escape and restores the trigger', async () => {
    mount(); await openChat(); await ask(); const trigger = await openSource(); await screen.findByRole('button', { name: 'Open private PDF' });
    expect(document.getElementById('main')?.closest('[inert]')).not.toBeNull(); const close = screen.getByRole('button', { name: 'Close source' }); expect(close).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true }); expect(screen.getByRole('button', { name: 'Recheck source' })).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Tab' }); expect(close).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Escape' }); expect(screen.queryByRole('dialog')).not.toBeInTheDocument(); expect(trigger).toHaveFocus(); expect(document.getElementById('main')?.closest('[inert]')).toBeNull();
  });
  it('recaptures focus if it is lost outside the dialog', async () => {
    mount(); await openChat(); await ask(); await openSource(); await screen.findByRole('button', { name: 'Open private PDF' });
    const field = screen.getByRole('textbox', { name: 'Your question' }); field.focus(); expect(screen.getByRole('button', { name: 'Close source' })).toHaveFocus();
  });
  it('keeps focus inside while a focused recheck control is replaced by loading state', async () => {
    const pending = deferred(); let pages = 0;
    mount(({ url }) => url.pathname.includes('/pages/') && ++pages === 2 ? pending.promise : undefined);
    await openChat(); await ask(); await openSource(); await screen.findByRole('button', { name: 'Open private PDF' });
    await userEvent.click(screen.getByRole('button', { name: 'Recheck source' }));
    expect(screen.getByRole('button', { name: 'Close source' })).toHaveFocus();
    await settle(pending, json(source));
  });
  it.each([404, 503])('shows source%s and never falls back to public/private URLs', async (status: number) => {
    const transport = mount(({ url }) => url.pathname.includes('/pages/') ? fail(status) : undefined);
    await openChat(); await ask(); await openSource(); expect(await screen.findByRole('alert')).toHaveTextContent(status === 404 ? 'Source unavailable' : 'temporarily unavailable');
    expect(screen.queryByRole('button', { name: 'Open private PDF' })).not.toBeInTheDocument(); expect(calls(transport, '/file')).toHaveLength(0);
    expect(transport.mock.calls.every(([url]) => typeof url === 'string' && url.startsWith('https://api.example.test/api/v1/'))).toBe(true);
  });
  it('removes a now-hidden answer and restores focus safely when its trigger no longer exists', async () => {
    mount(({ url }) => url.pathname.includes('/pages/') ? fail(404) : undefined);
    await openChat(); await ask(); const trigger = await openSource(); await screen.findByRole('alert'); expect(trigger.isConnected).toBe(false);
    expect(screen.queryByText('Synthetic laboratory target is 75%.')).not.toBeInTheDocument(); fireEvent.keyDown(document, { key: 'Escape' });
    expect(document.getElementById('main')).toHaveFocus(); expect(screen.getByText(/This answer's source changed/)).toBeVisible();
  });
  it('rejects a reingested document version rather than attaching new text to an old citation', async () => {
    mount(({ url }) => url.pathname.includes('/pages/') ? json({ ...source, document_version: 2, text: 'NEW_PRIVATE_VERSION' }) : undefined);
    await openChat(); await ask(); await openSource(); expect(await screen.findByRole('alert')).toHaveTextContent('source changed');
    expect(document.body).not.toHaveTextContent('NEW_PRIVATE_VERSION'); expect(screen.queryByText('Synthetic laboratory target is 75%.')).not.toBeInTheDocument(); expect(createUrl).not.toHaveBeenCalled();
  });
  it('prepares only a private PDF Blob at the correct page and revokes it on close', async () => {
    const transport = mount(); await openChat(); await ask(); const trigger = await openSource();
    await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' })); const frame = await screen.findByTitle('Private PDF, physical page 2');
    expect(frame).toHaveAttribute('src', 'blob:private-unit#page=2'); expect(calls(transport, '/pages/2')).toHaveLength(3);
    expect(new Headers(calls(transport, '/file')[0]?.headers).get('Authorization')).toBe(`Bearer ${token}`);
    expect(createUrl.mock.calls[0]?.[0].type).toBe('application/pdf'); fireEvent.keyDown(document, { key: 'Escape' }); expect(revokeUrl).toHaveBeenCalledWith('blob:private-unit'); expect(trigger).toHaveFocus();
  });
  it.each([['text/html', '%PDF-1.7'], ['application/pdf', '<html>PRIVATE_CANARY</html>']])('rejects private PDF media/signature errors', async (media: string, text: string) => {
    mount(({ url }) => url.pathname.endsWith('/file') ? new Response(text, { headers: { 'Content-Type': media } }) : undefined);
    await openChat(); await ask(); await openSource(); await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' }));
    expect(await screen.findByRole('alert')).toBeVisible(); expect(createUrl).not.toHaveBeenCalled(); expect(screen.queryByTitle('Private PDF, physical page 2')).not.toBeInTheDocument(); expect(document.body).not.toHaveTextContent('PRIVATE_CANARY');
  });
  it('checks version after PDF bytes arrive and discards bytes if reingest won the race', async () => {
    let pages = 0; mount(({ url }) => url.pathname.includes('/pages/') && ++pages === 3 ? json({ ...source, document_version: 2 }) : undefined);
    await openChat(); await ask(); await openSource(); await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('source changed'); expect(createUrl).not.toHaveBeenCalled(); expect(screen.queryByTitle('Private PDF, physical page 2')).not.toBeInTheDocument();
  });
  it('invalidates an already opened PDF and answer when a recheck observes ACL/deletion404', async () => {
    let hidden = false; mount(({ url }) => url.pathname.includes('/pages/') && hidden ? fail(404) : undefined);
    await openChat(); await ask(); await openSource(); await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' })); await screen.findByTitle('Private PDF, physical page 2');
    hidden = true; await userEvent.click(screen.getByRole('button', { name: 'Recheck source' })); await screen.findByRole('alert');
    expect(revokeUrl).toHaveBeenCalledWith('blob:private-unit'); expect(screen.queryByTitle('Private PDF, physical page 2')).not.toBeInTheDocument(); expect(screen.queryByText('Synthetic laboratory target is 75%.')).not.toBeInTheDocument();
  });
  it('rechecks when the document becomes visible again', async () => {
    const transport = mount(); await openChat(); await ask(); await openSource(); await screen.findByRole('button', { name: 'Open private PDF' });
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible'); fireEvent(document, new Event('visibilitychange'));
    await waitFor(() => { expect(calls(transport, '/pages/2')).toHaveLength(2); });
  });
  it('aborts a pending source request on auth-role change and rejects late private rendering', async () => {
    const pending = deferred(); const transport = mount(({ url }) => url.pathname.includes('/pages/') ? pending.promise : undefined);
    await openChat(); await ask(); await openSource(); fireEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(calls(transport, '/pages/2')[0]?.signal?.aborted).toBe(true); await settle(pending, json({ ...source, text: 'LATE_PRIVATE_SOURCE' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument(); expect(document.body).not.toHaveTextContent('LATE_PRIVATE_SOURCE'); expect(document.getElementById('main')?.closest('[inert]')).toBeNull();
  });
  it('suppresses a pending PDF on logout', async () => {
    const pending = deferred(); const transport = mount(({ url }) => url.pathname.endsWith('/file') ? pending.promise : undefined);
    await openChat(); await ask(); await openSource(); await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' }));
    await waitFor(() => { expect(calls(transport, '/file')).toHaveLength(1); }); fireEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(calls(transport, '/file')[0]?.signal?.aborted).toBe(true); await settle(pending, new Response('%PDF-1.7\nfixture', { headers: { 'Content-Type': 'application/pdf' } }));
    expect(createUrl).not.toHaveBeenCalled(); expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
  it('revokes an active private PDF when the role changes', async () => {
    mount(); await openChat(); await ask(); await openSource(); await userEvent.click(await screen.findByRole('button', { name: 'Open private PDF' })); await screen.findByTitle('Private PDF, physical page 2');
    fireEvent.click(screen.getByRole('radio', { name: 'Faculty' })); expect(revokeUrl).toHaveBeenCalledWith('blob:private-unit'); expect(screen.queryByTitle('Private PDF, physical page 2')).not.toBeInTheDocument();
  });
});

describe('lazy view error boundary', () => {
  it('shows a safe retry boundary instead of an exception payload', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    let broken = true;
    function View(): ReactNode { if (broken) throw new Error('PRIVATE_CHUNK_FAILURE'); return <p>View loaded.</p>; }
    render(<ViewBoundary onRetry={() => { broken = false; }}><View /></ViewBoundary>);
    expect(screen.getByRole('alert')).toHaveTextContent('This view could not be loaded'); expect(document.body).not.toHaveTextContent('PRIVATE_CHUNK_FAILURE');
    await userEvent.click(screen.getByRole('button', { name: 'Try loading again' })); expect(screen.getByText('View loaded.')).toBeVisible();
  });
});
