import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from '../App';
import { ApiClient } from '../api';
import { AuthProvider, SESSION_KEY } from '../auth';
import type { Capabilities, PublicPrincipal, Role } from '../types';

const token = 'synthetic.payload.signature';
const principal: PublicPrincipal = {
  subject: '00000000-0000-4000-8000-000000000001', role: 'student', branch: 'CSE_AIML', semester: 3,
  expires_at: '2099-12-06T12:00:00Z',
};
const capabilities: Capabilities = {
  protocols: ['rest-v1'], calculation_version: 1, citation_rule_version: 2, rag_mode: 'extractive',
  search_backend: 'local', local_model_ready: true, remote_ai_enabled: false, remote_capability_verified: false,
  cr_login_enabled: true, faculty_login_enabled: false, degraded_reasons: [],
};
const json = (body: unknown, status = 200): Response => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const httpError = (status: number, code = 'invalid_token'): Response => json({ error: { code, message: 'PRIVATE_CANARY', trace_id: 'a'.repeat(32) } }, status);
interface RouteContext { path: string; options: RequestInit | undefined }
type Handler = (context: RouteContext) => Response | Promise<Response> | undefined;

function mount(handler?: Handler): ReturnType<typeof vi.fn<typeof fetch>> {
  const transport = vi.fn<typeof fetch>().mockImplementation((input: RequestInfo | URL, options?: RequestInit) => {
    const path = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url).pathname;
    const custom = handler?.({ path, options });
    if (custom) return Promise.resolve(custom);
    if (path === '/api/v1/auth/student' || path === '/api/v1/auth/cr' || path === '/api/v1/auth/faculty') {
      const role = path.endsWith('/cr') ? 'cr' : path.endsWith('/faculty') ? 'faculty' : 'student';
      return Promise.resolve(json({ access_token: token, token_type: 'bearer', expires_in: 3600, principal: { ...principal, role } }));
    }
    if (path === '/api/v1/auth/me') return Promise.resolve(json(principal));
    if (path === '/api/v1/capabilities') return Promise.resolve(json(capabilities));
    if (path === '/api/v1/auth/logout') return Promise.resolve(new Response(null, { status: 204 }));
    return Promise.reject(new Error('Unexpected request'));
  });
  const api = new ApiClient('https://api.example.test', transport);
  render(<AuthProvider api={api}><App /></AuthProvider>);
  return transport;
}

function requestUrl(input: RequestInfo | URL): string {
  return typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
}

function deferredResponse(): { promise: Promise<Response>; resolve: (response: Response) => void } {
  let resolve: (response: Response) => void = () => { throw new Error('Uninitialized response'); };
  const promise = new Promise<Response>((done) => { resolve = done; });
  return { promise, resolve };
}

async function signIn(): Promise<void> {
  await screen.findByRole('button', { name: /Start a student session/ });
  await userEvent.click(screen.getByRole('button', { name: /Start a student session/ }));
  await screen.findByRole('button', { name: 'Sign out' });
}

describe('session foundation', () => {
  it('makes zero protected requests without a stored token and explains guest limitations', async () => {
    const transport = mount();
    await screen.findByRole('button', { name: /Start a student session/ });
    expect(transport).not.toHaveBeenCalled();
    expect(screen.getByText(/previous attendance cannot be recovered/)).toBeVisible();
    expect(screen.getByText('Sign in to check services.')).toBeVisible();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Staff passcode')).not.toBeInTheDocument();
  });

  it('verifies an issued token through me before storage/capabilities and revokes on logout', async () => {
    const transport = mount();
    await signIn();
    await screen.findByText('Ready');
    expect(transport.mock.calls.map(([url]) => requestUrl(url).replace('https://api.example.test', '')))
      .toEqual(['/api/v1/auth/student', '/api/v1/auth/me', '/api/v1/capabilities']);
    expect(sessionStorage.getItem(SESSION_KEY)).toBe(token);
    expect(localStorage.length).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    await screen.findByRole('button', { name: /Start a student session/ });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
    expect(transport.mock.calls.at(-1)?.[0]).toBe('https://api.example.test/api/v1/auth/logout');
  });

  it('revalidates a stored token before displaying principal or service state', async () => {
    sessionStorage.setItem(SESSION_KEY, token);
    const pending = deferredResponse();
    const transport = mount(({ path }) => path.endsWith('/me') ? pending.promise : undefined);
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
    expect(transport).toHaveBeenCalledTimes(1);
    await act(async () => { pending.resolve(json(principal)); await pending.promise; });
    await screen.findByRole('button', { name: 'Sign out' });
    await screen.findByText('Ready');
  });

  it.each([401, 503])('clears restored token when me fails with %s', async (status: number) => {
    sessionStorage.setItem(SESSION_KEY, token);
    const transport = mount(({ path }) => path.endsWith('/me') ? httpError(status) : undefined);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveFocus();
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument();
    expect(transport.mock.calls.some(([url]) => requestUrl(url).endsWith('/capabilities'))).toBe(false);
    expect(document.body).not.toHaveTextContent('PRIVATE_CANARY');
  });

  it('rejects a malformed restored principal', async () => {
    sessionStorage.setItem(SESSION_KEY, token);
    mount(({ path }) => path.endsWith('/me') ? json({ role: 'faculty' }) : undefined);
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid response');
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });

  it('rejects inconsistent login/me principals and revokes the candidate', async () => {
    const transport = mount(({ path }) => path.endsWith('/me') ? json({ ...principal, role: 'faculty' }) : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('inconsistent session details');
    await waitFor(() => { expect(transport.mock.calls.some(([url]) => requestUrl(url).endsWith('/logout'))).toBe(true); });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
  });

  it('uses the server-confirmed role rather than the selected login label', async () => {
    mount(({ path }) => path.endsWith('/student')
      ? json({ access_token: token, token_type: 'bearer', expires_in: 3600, principal: { ...principal, role: 'cr' } })
      : path.endsWith('/me') ? json({ ...principal, role: 'cr' }) : undefined);
    await signIn();
    expect(screen.getByRole('radio', { name: 'Class representative' })).toBeChecked();
    expect(screen.getByText('Verified role').parentElement).toHaveTextContent('Class representative');
  });

  it.each([{ role: 'cr', label: 'Class representative' }, { role: 'faculty', label: 'Faculty' }] satisfies { role: Role; label: string }[])(
    'submits $role credentials only to the real role endpoint and clears the passcode', async ({ role, label }) => {
      const transport = mount(({ path }) => path.endsWith('/me') ? json({ ...principal, role }) : undefined);
      await screen.findByRole('button', { name: /Start a student session/ });
      await userEvent.click(screen.getByRole('radio', { name: label }));
      const field = screen.getByLabelText('Staff passcode');
      await userEvent.type(field, 'test-only-passcode');
      await userEvent.click(screen.getByRole('button', { name: /Verify staff access/ }));
      await screen.findByRole('button', { name: 'Sign out' });
      expect(transport.mock.calls[0]?.[0]).toBe(`https://api.example.test/api/v1/auth/${role}`);
      expect(transport.mock.calls[0]?.[1]?.body).toBe(JSON.stringify({ branch: 'CSE_AIML', semester: 3, passcode: 'test-only-passcode' }));
      expect(field).toHaveValue('');
      expect(sessionStorage.length).toBe(1);
      expect(sessionStorage.getItem(SESSION_KEY)).not.toContain('passcode');
      expect(localStorage.length).toBe(0);
    },
  );

  it('shows server-disabled staff access, keeps a labeled field and focuses the error', async () => {
    mount(({ path }) => path.endsWith('/faculty') ? httpError(503, 'role_disabled') : undefined);
    await screen.findByRole('button', { name: /Start a student session/ });
    await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    await userEvent.type(screen.getByLabelText('Staff passcode'), 'test-only-passcode');
    await userEvent.click(screen.getByRole('button', { name: /Verify staff access/ }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('staff login is disabled by the server');
    expect(alert).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Staff login disabled' })).toBeDisabled();
    expect(screen.getByLabelText('Staff passcode')).toHaveValue('');
    expect(screen.getByRole('radio', { name: /Faculty · disabled/ })).toBeVisible();
    await userEvent.click(screen.getByRole('radio', { name: 'Student' }));
    expect(screen.queryByLabelText('Staff passcode')).not.toBeInTheDocument();
  });

  it('aborts an in-flight login on role change and discards its late result', async () => {
    const pending = deferredResponse();
    const transport = mount(({ path }) => path.endsWith('/student') ? pending.promise : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    const oldSignal = transport.mock.calls[0]?.[1]?.signal;
    await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(oldSignal?.aborted).toBe(true);
    await act(async () => { pending.resolve(json({ access_token: token, token_type: 'bearer', expires_in: 3600, principal })); await pending.promise; });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.getByLabelText('Staff passcode')).toBeVisible();
    expect(transport).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('revokes a candidate and aborts me when role changes during verification', async () => {
    const pending = deferredResponse();
    const transport = mount(({ path }) => path.endsWith('/me') ? pending.promise : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    await waitFor(() => { expect(transport).toHaveBeenCalledTimes(2); });
    const meSignal = transport.mock.calls[1]?.[1]?.signal;
    await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(meSignal?.aborted).toBe(true);
    await act(async () => { pending.resolve(json(principal)); await pending.promise; });
    await waitFor(() => { expect(transport.mock.calls.at(-1)?.[0]).toBe('https://api.example.test/api/v1/auth/logout'); });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });

  it('clears capability data immediately and rejects stale responses during role change', async () => {
    const pending = deferredResponse();
    const transport = mount(({ path }) => path.endsWith('/capabilities') ? pending.promise : undefined);
    await signIn();
    const requestSignal = transport.mock.calls[2]?.[1]?.signal;
    await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(requestSignal?.aborted).toBe(true);
    await act(async () => { pending.resolve(json(capabilities)); await pending.promise; });
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.getByText('Sign in to check services.')).toBeVisible();
  });

  it('clears authentication on a protected capabilities401', async () => {
    mount(({ path }) => path.endsWith('/capabilities') ? httpError(401) : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid or expired');
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument();
  });

  it('expires a verified stored session and aborts pending protected work', async () => {
    vi.useFakeTimers();
    sessionStorage.setItem(SESSION_KEY, token);
    const pending = deferredResponse();
    const transport = mount(({ path }) => path.endsWith('/me') ? json({ ...principal, expires_at: new Date(Date.now() + 1000).toISOString() })
      : path.endsWith('/capabilities') ? pending.promise : undefined);
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeVisible();
    const requestSignal = transport.mock.calls[1]?.[1]?.signal;
    await act(async () => { await vi.advanceTimersByTimeAsync(1001); });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(requestSignal?.aborted).toBe(true);
    expect(screen.getByRole('alert')).toHaveTextContent('session has expired');
    await act(async () => { pending.resolve(json(capabilities)); await pending.promise; });
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
  });

  it('rejects an already expired me response before capabilities', async () => {
    sessionStorage.setItem(SESSION_KEY, token);
    const transport = mount(({ path }) => path.endsWith('/me') ? json({ ...principal, expires_at: '2000-01-01T00:00:00Z' }) : undefined);
    expect(await screen.findByRole('alert')).toHaveTextContent('session has expired');
    expect(transport).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });

  it('shows sanitized server errors and leaves student login retryable', async () => {
    mount(({ path }) => path.endsWith('/student') ? httpError(500) : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('could not complete');
    expect(document.body).not.toHaveTextContent('PRIVATE_CANARY');
    expect(screen.getByRole('button', { name: /Start a student session/ })).toBeEnabled();
  });

  it('keeps a wrong staff passcode retryable and clears it after denial', async () => {
    mount(({ path }) => path.endsWith('/cr') ? httpError(401, 'invalid_credentials') : undefined);
    await screen.findByRole('button', { name: /Start a student session/ });
    await userEvent.click(screen.getByRole('radio', { name: 'Class representative' }));
    await userEvent.type(screen.getByLabelText('Staff passcode'), 'wrong-test-passcode');
    await userEvent.click(screen.getByRole('button', { name: /Verify staff access/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('passcode was not accepted');
    expect(screen.getByLabelText('Staff passcode')).toHaveValue('');
    expect(screen.getByRole('button', { name: /Verify staff access/ })).toBeEnabled();
  });

  it('shows throttling and the server retry interval', async () => {
    mount(({ path }) => path.endsWith('/student')
      ? new Response(JSON.stringify({ error: { code: 'rate_limited', message: 'PRIVATE_CANARY', trace_id: 'a'.repeat(32) } }), {
        status: 429, headers: { 'Content-Type': 'application/json', 'Retry-After': '60' },
      }) : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Try again in 60 seconds.');
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
  });

  it('revokes a verified candidate if session storage cannot persist it', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('Denied', 'SecurityError'); });
    const transport = mount();
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Session storage is unavailable');
    await waitFor(() => { expect(transport.mock.calls.at(-1)?.[0]).toBe('https://api.example.test/api/v1/auth/logout'); });
    expect(transport.mock.calls.some(([url]) => requestUrl(url).endsWith('/capabilities'))).toBe(false);
  });

  it('shows network failure without sensitive exception content', async () => {
    mount(({ path }) => path.endsWith('/student') ? Promise.reject(new Error('SECRET_URL')) : undefined);
    await userEvent.click(await screen.findByRole('button', { name: /Start a student session/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not reach the server');
    expect(document.body).not.toHaveTextContent('SECRET_URL');
  });

  it('reports failed logout revocation while keeping local data cleared', async () => {
    mount(({ path }) => path.endsWith('/logout') ? httpError(503) : undefined);
    await signIn();
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('server revocation could not be confirmed');
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
  });

  it('allows a failed capabilities request to retry without claiming readiness', async () => {
    let attempts = 0;
    mount(({ path }) => path.endsWith('/capabilities') && attempts++ === 0 ? httpError(503) : undefined);
    await signIn();
    const retry = await screen.findByRole('button', { name: 'Check services again' });
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
    await userEvent.click(retry);
    expect(await screen.findByText('Ready')).toBeVisible();
  });

  it('never promotes remote configuration into verified provider readiness', async () => {
    mount(({ path }) => path.endsWith('/capabilities') ? json({ ...capabilities, remote_ai_enabled: true, rag_mode: 'live', degraded_reasons: ['REMOTE_CAPABILITY_UNVERIFIED'] }) : undefined);
    await signIn();
    expect(await screen.findByText('Remote AI is configured; provider capability is unverified.')).toBeVisible();
    expect(screen.getByText('Live generation configured')).toBeVisible();
  });

  it('handles inaccessible sessionStorage without sending protected requests', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new DOMException('Denied', 'SecurityError'); });
    const transport = mount();
    expect(await screen.findByRole('alert')).toHaveTextContent('Session storage is unavailable');
    expect(transport).not.toHaveBeenCalled();
  });

  it('offers keyboard-operable role labels and clears a staff field on role change', async () => {
    mount();
    await screen.findByRole('button', { name: /Start a student session/ });
    const student = screen.getByRole('radio', { name: 'Student' });
    student.focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(screen.getByRole('radio', { name: 'Class representative' })).toBeChecked();
    const field = screen.getByLabelText('Staff passcode');
    fireEvent.change(field, { target: { value: 'test-passcode' } });
    await userEvent.click(screen.getByRole('radio', { name: 'Faculty' }));
    expect(screen.getByLabelText('Staff passcode')).toHaveValue('');
  });
});
