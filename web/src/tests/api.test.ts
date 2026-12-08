import { describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiError, dashboardSession, resolveApiOrigin } from '../api';
import { ABSTENTION, citationForTag, isAnswer, isCapabilities, isDocumentPage, isPublicPrincipal, isTokenResponse, normalizeQuestion, trimQuestion } from '../types';
import type { Answer, Citation, DocumentPage, PublicPrincipal } from '../types';

const principal: PublicPrincipal = {
  subject: '00000000-0000-4000-8000-000000000001', role: 'student', branch: 'CSE_AIML', semester: 3,
  expires_at: '2099-12-06T12:00:00Z',
};
const token = { access_token: 'synthetic.payload.signature', token_type: 'bearer', expires_in: 3600, principal };
const signal = (): AbortSignal => new AbortController().signal;
const json = (body: unknown, status = 200, headers: Record<string, string> = {}): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

describe('API configuration', () => {
  it('binds the default native transport to globalThis', async () => {
    const transport = vi.fn(function (this: unknown): Promise<Response> {
      if (this !== globalThis) throw new TypeError('Illegal invocation');
      return Promise.resolve(json(token));
    });
    vi.stubGlobal('fetch', transport);
    const api = new ApiClient('https://api.example.test');
    const response = await api.login({ role: 'student', payload: { branch: 'CSE_AIML', semester: 3 } }, signal());
    expect(response.principal).toEqual(principal);
    expect(transport).toHaveBeenCalledOnce();
  });

  it('uses loopback only in development and an explicit HTTPS production origin', () => {
    expect(resolveApiOrigin(undefined, false)).toBe('http://localhost:8000');
    expect(resolveApiOrigin('http://127.0.0.1:8000/', false)).toBe('http://127.0.0.1:8000');
    expect(resolveApiOrigin('https://api.example.test/', true)).toBe('https://api.example.test');
  });
  it('preserves the explicit local packaging selector at build time', () => {
    vi.stubGlobal('location', undefined);
    expect(resolveApiOrigin('local-loopback', true)).toBe('local-loopback');
  });
  it.each(['http://127.0.0.1:8080', 'http://localhost:8080', 'http://[::1]:8080'])('resolves local packaging only against the actual loopback origin %s', (origin: string) => {
    vi.stubGlobal('location', { origin });
    expect(resolveApiOrigin('local-loopback', true)).toBe(origin);
  });
  it.each(['http://campus.example', 'https://campus.example', 'https://localhost:8080', 'null', 'file://'])('rejects the local selector on unsupported browser origin %s', (origin: string) => {
    vi.stubGlobal('location', { origin });
    expect(() => resolveApiOrigin('local-loopback', true)).toThrow(ApiError);
  });
  it.each([undefined, '', 'http://localhost:8000', 'http://api.example.test', 'javascript:alert(1)', 'https:example.test',
    'https://user:secret@example.test', 'https://example.test/path', 'https://example.test/..',
    'https://example.test?token=secret', 'https://example.test/#secret', ' https://example.test', 'https://example.test\\path', 123])('rejects invalid production config %s without echoing it', (value: unknown) => {
    expect(() => resolveApiOrigin(value, true)).toThrow(ApiError);
    try { resolveApiOrigin(value, true); }
    catch (error: unknown) { expect(String(error)).not.toContain('secret'); }
  });
  it('does not read provider variables or expose arbitrary VITE variables', async () => {
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test');
    vi.stubEnv('VITE_UNEXPECTED_SECRET', 'secret-build-canary');
    vi.stubEnv('JWT_SECRET', 'secret-server-canary');
    const config = await import('../../vite.config');
    if (typeof config.default !== 'function') throw new Error('Expected config factory');
    const options = config.default({ mode: 'production', command: 'build' });
    expect(options.envPrefix).toEqual([]);
    expect(options.envDir).toBe(false);
    expect(options.define).toEqual({ 'import.meta.env.VITE_API_BASE_URL': JSON.stringify('https://api.example.test') });
    expect(JSON.stringify(options.define)).not.toContain('canary');
    const source = await import('../api?raw');
    expect(source.default).not.toMatch(/process\.env|import\.meta\.env|loadEnv/);
  });
});

const testCitation: Citation = { doc_id: 'SYNTHETIC', page: 2, chunk_id: 'CHUNK_A', document_version: 1, title: 'Synthetic circular', excerpt: 'Synthetic laboratory target is 75%.' };
const testAnswer: Answer = { text: 'Synthetic laboratory target is 75%. [SYNTHETIC:p.2]', citations: [testCitation], mode: 'extractive', provider: null, model: null, cache_hit: false, corpus_generation: 1, degraded_reason: null, trace_id: 'a'.repeat(32) };
const testPage: DocumentPage = { doc_id: 'SYNTHETIC', page: 2, document_version: 1, title: 'Synthetic circular', text: 'Synthetic laboratory target is 75%.', provenance: 'synthetic', source_url: null, pdf_endpoint: '/api/v1/documents/SYNTHETIC/file' };

describe('chat and source wire contracts', () => {
  it('accepts actual generated/extractive/degraded/abstained unions', () => {
    expect(isAnswer(testAnswer)).toBe(true);
    expect(isAnswer({ ...testAnswer, mode: 'generated', provider: 'groq', model: 'operator-verified-model' })).toBe(true);
    expect(isAnswer({ ...testAnswer, degraded_reason: 'LOCAL_MODEL_UNAVAILABLE' })).toBe(true);
    expect(isAnswer({ ...testAnswer, text: ABSTENTION, citations: [], mode: 'abstained' })).toBe(true);
  });
  it.each([
    { ...testAnswer, text: 'An untagged claim.' },
    { ...testAnswer, text: 'Claim. [HIDDEN:p.2]' },
    { ...testAnswer, text: 'Claim. [SYNTHETIC:p.0]' },
    { ...testAnswer, text: 'Claim. [SYNTHETIC:p.301]' },
    { ...testAnswer, text: 'Claim. [SYNTHETIC:p.2] Another. [HIDDEN:p.1]' },
    { ...testAnswer, text: ABSTENTION, citations: [] },
    { ...testAnswer, text: `${ABSTENTION} Extra. [SYNTHETIC:p.2]` },
    { ...testAnswer, citations: [{ ...testCitation, document_version: true }] },
    { ...testAnswer, citations: [testCitation, testCitation] },
    { ...testAnswer, citations: [testCitation, { ...testCitation, chunk_id: 'CHUNK_B', document_version: 2 }] },
    { ...testAnswer, degraded_reason: 'invented' },
    { ...testAnswer, role: 'faculty' },
    { ...testAnswer, mode: 'generated', provider: null, model: null },
    { ...testAnswer, mode: 'abstained' },
  ])('rejects inconsistent or invalid citation/answer payloads', (candidate: unknown) => {
    expect(isAnswer(candidate)).toBe(false);
  });
  it('matches exact tags only to typed doc/page objects, including multiple citations', () => {
    const second: Citation = { ...testCitation, doc_id: 'SECOND', page: 3, chunk_id: 'CHUNK_B' };
    expect(isAnswer({ ...testAnswer, text: 'Both sources. [SYNTHETIC:p.2] [SECOND:p.3]', citations: [testCitation, second] })).toBe(true);
    expect(citationForTag('[SYNTHETIC:p.2]', [testCitation])).toEqual(testCitation);
    expect(citationForTag('[SYNTHETIC:p.02]', [testCitation])).toBeUndefined();
    expect(citationForTag('[SYNTHETIC:p.3]', [testCitation])).toBeUndefined();
  });
  it('counts Unicode code points, matches server whitespace and rejects malformed strings', () => {
    expect(normalizeQuestion(` \n${'😀'.repeat(500)}\u0085`)).toHaveLength(1000);
    expect(() => normalizeQuestion('😀'.repeat(501))).toThrow('1–500');
    expect(() => normalizeQuestion(' \n\u0085')).toThrow();
    expect(() => normalizeQuestion('\ud800')).toThrow();
    expect(trimQuestion('\u001c\u0085 hello \u3000')).toBe('hello');
    expect(trimQuestion('\ufeffhello')).toBe('\ufeffhello');
  });
  it('posts only trimmed question and returns the guarded Answer', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(principal)).mockResolvedValueOnce(json(testAnswer));
    const api = new ApiClient('https://api.example.test', fetcher); const controller = new AbortController();
    const session = dashboardSession(await api.me(token.access_token, controller.signal));
    await expect(session.chat('  What is the target?  ', signal())).resolves.toEqual(testAnswer);
    expect(fetcher.mock.calls[1]?.[0]).toBe('https://api.example.test/api/v1/chat');
    expect(fetcher.mock.calls[1]?.[1]?.body).toBe(JSON.stringify({ question: 'What is the target?' }));
    expect(() => session.chat('😀'.repeat(501), signal())).toThrow(); expect(fetcher).toHaveBeenCalledTimes(2);
    controller.abort();
  });
  it('preserves a safe provider-unavailable503 code without fabricating an answer', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(principal)).mockResolvedValueOnce(json({ error: { code: 'PROVIDER_UNAVAILABLE', message: 'provider secret', trace_id: 'a'.repeat(32) } }, 503));
    const controller = new AbortController(); const api = new ApiClient('https://api.example.test', fetcher);
    const session = dashboardSession(await api.me(token.access_token, controller.signal));
    await expect(session.chat('Question', signal())).rejects.toMatchObject({ code: 'PROVIDER_UNAVAILABLE', status: 503, message: 'The answer provider is unavailable. Retry when it is available.' }); controller.abort();
  });
  it('accepts only canonical private PDF endpoints and requested source identities', async () => {
    expect(isDocumentPage(testPage)).toBe(true);
    expect(isDocumentPage({ ...testPage, pdf_endpoint: 'https://public.example/private.pdf' })).toBe(false);
    expect(isDocumentPage({ ...testPage, pdf_endpoint: '/api/v1/documents/HIDDEN/file' })).toBe(false);
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(principal)).mockResolvedValueOnce(json({ ...testPage, page: 3 }));
    const controller = new AbortController(); const api = new ApiClient('https://api.example.test', fetcher); const session = dashboardSession(await api.me(token.access_token, controller.signal));
    await expect(session.page('SYNTHETIC', 2, signal())).rejects.toThrow('different source');
    await expect(session.page('../HIDDEN', 2, signal())).rejects.toThrow('Invalid source'); expect(fetcher).toHaveBeenCalledTimes(2); controller.abort();
  });
  it('fetches PDF bytes with bearer headers and never follows source_url or token query strings', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(principal)).mockResolvedValueOnce(new Response('%PDF-1.7\nsynthetic fixture', { headers: { 'Content-Type': 'application/pdf' } }));
    const controller = new AbortController(); const session = dashboardSession(await new ApiClient('https://api.example.test', fetcher).me(token.access_token, controller.signal));
    const blob = await session.pdf('SYNTHETIC', signal()); expect(blob.type).toBe('application/pdf');
    expect(fetcher.mock.calls[1]?.[0]).toBe('https://api.example.test/api/v1/documents/SYNTHETIC/file');
    expect(new Headers(fetcher.mock.calls[1]?.[1]?.headers).get('Authorization')).toBe(`Bearer ${token.access_token}`);
    expect(fetcher.mock.calls[1]?.[1]).toMatchObject({ credentials: 'omit', cache: 'no-store', redirect: 'error' }); controller.abort();
  });
  it.each([['text/html', '%PDF-1.7'], ['application/pdf', '<html>secret</html>'], ['application/json', '{"secret":true}']])('rejects PDF media/signature failures', async (media: string, content: string) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(principal)).mockResolvedValueOnce(new Response(content, { headers: { 'Content-Type': media } }));
    const controller = new AbortController(); const session = dashboardSession(await new ApiClient('https://api.example.test', fetcher).me(token.access_token, controller.signal));
    await expect(session.pdf('SYNTHETIC', signal())).rejects.toMatchObject({ kind: 'response' }); controller.abort();
  });
});

describe('runtime DTO guards', () => {
  it('accepts actual auth DTOs and rejects unknown fields and invalid discriminants', () => {
    expect(isTokenResponse(token)).toBe(true);
    expect(isPublicPrincipal({ ...principal, jti: 'hidden' })).toBe(false);
    expect(isPublicPrincipal({ ...principal, role: 'admin' })).toBe(false);
    expect(isPublicPrincipal({ ...principal, semester: true })).toBe(false);
    expect(isPublicPrincipal({ ...principal, expires_at: '2026-01-01' })).toBe(false);
    expect(isTokenResponse({ ...token, access_token: 'not-a-jwt' })).toBe(false);
    expect(isTokenResponse({ ...token, expires_in: 0 })).toBe(false);
    expect(isTokenResponse({ ...token, token_type: 'cookie' })).toBe(false);
    expect(isCapabilities({ local_model_ready: true })).toBe(false);
  });
});

describe('request boundary', () => {
  it('sends real role route, exact payload and bearer only in headers', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(json(token)).mockResolvedValueOnce(json(principal));
    const api = new ApiClient('https://api.example.test', fetcher);
    await api.login({ role: 'cr', payload: { branch: 'CSE_AIML', semester: 3, passcode: 'unit-test-passcode' } }, signal());
    await api.me(token.access_token, signal());
    expect(fetcher.mock.calls[0]?.[0]).toBe('https://api.example.test/api/v1/auth/cr');
    expect(fetcher.mock.calls[0]?.[1]?.body).toBe(JSON.stringify({ branch: 'CSE_AIML', semester: 3, passcode: 'unit-test-passcode' }));
    const options = fetcher.mock.calls[1]?.[1];
    expect(new Headers(options?.headers).get('Authorization')).toBe(`Bearer ${token.access_token}`);
    expect(options).toMatchObject({ credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer' });
    expect(fetcher.mock.calls[1]?.[0]).toBe('https://api.example.test/api/v1/auth/me');
  });
  it.each([{}, { ...principal, role: 'admin' }, { ...principal, role: null }, null, []])('rejects invalid successful response shape', async (body: unknown) => {
    const api = new ApiClient('https://api.example.test', vi.fn<typeof fetch>().mockResolvedValue(json(body)));
    await expect(api.me('synthetic.payload.signature', signal())).rejects.toMatchObject({ kind: 'response' });
  });
  it.each(['not JSON', '<html>secret provider stack</html>'])('rejects invalid JSON without reflecting content', async (body: string) => {
    const api = new ApiClient('https://api.example.test', vi.fn<typeof fetch>().mockResolvedValue(new Response(body)));
    await expect(api.me('token', signal())).rejects.toThrow('The server returned an invalid response.');
  });
  it('rejects mislabeled JSON and oversized responses', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(JSON.stringify(principal)))
      .mockResolvedValueOnce(json({ secret: 'x'.repeat(65537) }));
    const api = new ApiClient('https://api.example.test', fetcher);
    await expect(api.me('token', signal())).rejects.toMatchObject({ kind: 'response' });
    await expect(api.me('token', signal())).rejects.toMatchObject({ kind: 'response' });
  });
  it.each([401, 403, 409, 422, 429, 500, 503])('sanitizes HTTP %s and preserves bounded diagnostic fields', async (status: number) => {
    const body = { error: { code: status === 429 ? 'rate_limited' : 'internal_secret', message: 'passcode-provider-secret', trace_id: 'a'.repeat(32) } };
    const api = new ApiClient('https://api.example.test', vi.fn<typeof fetch>().mockResolvedValue(json(body, status, { 'Retry-After': '60' })));
    try { await api.me('token', signal()); throw new Error('Expected rejection'); }
    catch (error: unknown) {
      expect(error).toBeInstanceOf(ApiError);
      if (!(error instanceof ApiError)) throw error;
      expect(error.status).toBe(status);
      expect(error.traceId).toBe('a'.repeat(32));
      expect(error.retryAfter).toBe(60);
      expect(JSON.stringify(error)).not.toMatch(/passcode-provider-secret|internal_secret/);
      expect(error.message).not.toContain('secret');
    }
  });
  it('handles malformed HTTP errors and rejects invalid retry headers', async () => {
    const api = new ApiClient('https://api.example.test', vi.fn<typeof fetch>().mockResolvedValue(new Response('raw secret', { status: 503, headers: { 'Retry-After': 'Infinity' } })));
    await expect(api.me('token', signal())).rejects.toMatchObject({ kind: 'http', status: 503, traceId: null, retryAfter: null });
  });
  it('classifies network failure without leaking the original exception', async () => {
    const api = new ApiClient('https://api.example.test', vi.fn<typeof fetch>().mockRejectedValue(new Error('private URL token secret')));
    await expect(api.me('token', signal())).rejects.toThrow('Could not reach the server. Check your connection and try again.');
  });
  it('does not send an already cancelled request', async () => {
    const fetcher = vi.fn<typeof fetch>();
    const controller = new AbortController(); controller.abort();
    await expect(new ApiClient('https://api.example.test', fetcher).me('token', controller.signal)).rejects.toMatchObject({ kind: 'cancelled' });
    expect(fetcher).not.toHaveBeenCalled();
  });
  it('discards a late response even if transport ignores cancellation', async () => {
    const controller = new AbortController();
    const fetcher = vi.fn<typeof fetch>().mockImplementation(() => { controller.abort(); return Promise.resolve(json(principal)); });
    await expect(new ApiClient('https://api.example.test', fetcher).me('token', controller.signal)).rejects.toMatchObject({ kind: 'cancelled' });
  });
  it('requires empty 204 logout rather than accepting a JSON success', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(null, { status: 204 })).mockResolvedValueOnce(json(null));
    const api = new ApiClient('https://api.example.test', fetcher);
    await expect(api.logout('token', signal())).resolves.toBeUndefined();
    await expect(api.logout('token', signal())).rejects.toMatchObject({ kind: 'response' });
  });
});
