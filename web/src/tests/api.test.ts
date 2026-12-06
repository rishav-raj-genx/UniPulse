import { describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiError, resolveApiOrigin } from '../api';
import { isCapabilities, isPublicPrincipal, isTokenResponse } from '../types';
import type { PublicPrincipal } from '../types';

const principal: PublicPrincipal = {
  subject: '00000000-0000-4000-8000-000000000001', role: 'student', branch: 'CSE_AIML', semester: 3,
  expires_at: '2099-12-06T12:00:00Z',
};
const token = { access_token: 'synthetic.payload.signature', token_type: 'bearer', expires_in: 3600, principal };
const signal = (): AbortSignal => new AbortController().signal;
const json = (body: unknown, status = 200, headers: Record<string, string> = {}): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });

describe('API configuration', () => {
  it('uses loopback only in development and an explicit HTTPS production origin', () => {
    expect(resolveApiOrigin(undefined, false)).toBe('http://localhost:8000');
    expect(resolveApiOrigin('http://127.0.0.1:8000/', false)).toBe('http://127.0.0.1:8000');
    expect(resolveApiOrigin('https://api.example.test/', true)).toBe('https://api.example.test');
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
