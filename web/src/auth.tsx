import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { ApiError } from './api';
import type { ApiClient } from './api';
import type { Capabilities, LoginInput, PublicPrincipal, RemoteState, Role } from './types';

export const SESSION_KEY = 'unipulse.access-token';
type AuthState =
  | { status: 'signed-out' | 'checking' | 'signing-out' }
  | { status: 'signed-in'; principal: PublicPrincipal };
interface AuthContextValue {
  state: AuthState;
  role: Role;
  error: ApiError | null;
  capabilities: RemoteState<Capabilities>;
  disabledRoles: readonly Role[];
  login: (input: LoginInput) => Promise<void>;
  logout: () => Promise<void>;
  changeRole: (role: Role) => Promise<void>;
  refreshCapabilities: () => Promise<void>;
}
interface AuthProviderProps { api: ApiClient; children: ReactNode }
interface SessionScope { controller: AbortController; token: string | null }

const AuthContext = createContext<AuthContextValue | null>(null);

function storageError(): ApiError {
  return new ApiError('storage', 'Session storage is unavailable. Allow session storage before signing in.');
}

function removeToken(): ApiError | null {
  try { sessionStorage.removeItem(SESSION_KEY); return null; }
  catch { return storageError(); }
}

function samePrincipal(first: PublicPrincipal, second: PublicPrincipal): boolean {
  return first.subject === second.subject && first.role === second.role &&
    first.semester === second.semester && first.expires_at === second.expires_at;
}

function safeFailure(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError('session', 'The session could not be verified. Try again.');
}

export function AuthProvider({ api, children }: AuthProviderProps): ReactNode {
  const [state, setState] = useState<AuthState>({ status: 'checking' });
  const [role, setRole] = useState<Role>('student');
  const [error, setError] = useState<ApiError | null>(null);
  const [capabilities, setCapabilities] = useState<RemoteState<Capabilities>>({ status: 'idle' });
  const [disabledRoles, setDisabledRoles] = useState<readonly Role[]>([]);
  const scope = useRef<SessionScope | null>(null);

  const reset = useCallback((status: 'signed-out' | 'checking' | 'signing-out', failure: ApiError | null = null): SessionScope => {
    if (scope.current) { scope.current.controller.abort(); scope.current.token = null; }
    const next: SessionScope = { controller: new AbortController(), token: null };
    scope.current = next;
    setState({ status });
    setCapabilities({ status: 'idle' });
    setDisabledRoles([]);
    setError(removeToken() ?? failure);
    return next;
  }, []);

  const loadCapabilities = useCallback(async (current: SessionScope): Promise<void> => {
    if (!current.token || current.controller.signal.aborted) return;
    setCapabilities({ status: 'loading' });
    try {
      const data = await api.capabilities(current.token, current.controller.signal);
      if (scope.current !== current) return;
      setCapabilities({ status: 'ready', data });
      setDisabledRoles([
        ...(data.cr_login_enabled ? [] : ['cr'] satisfies Role[]),
        ...(data.faculty_login_enabled ? [] : ['faculty'] satisfies Role[]),
      ]);
    } catch (failure: unknown) {
      if (scope.current !== current) return;
      const problem = safeFailure(failure);
      if (problem.status === 401) reset('signed-out', problem);
      else setCapabilities({ status: 'error', message: problem.message });
    }
  }, [api, reset]);

  const accept = useCallback(async (current: SessionScope, principal: PublicPrincipal): Promise<void> => {
    if (scope.current !== current || current.controller.signal.aborted || !current.token) return;
    if (Date.parse(principal.expires_at) <= Date.now()) {
      throw new ApiError('session', 'Your session has expired. Start a new session.');
    }
    try { sessionStorage.setItem(SESSION_KEY, current.token); }
    catch { throw storageError(); }
    setState({ status: 'signed-in', principal });
    setRole(principal.role);
    setError(null);
    await loadCapabilities(current);
  }, [loadCapabilities]);

  const revoke = useCallback(async (current: SessionScope, token: string, failure: ApiError | null = null): Promise<void> => {
    try {
      await api.logout(token, current.controller.signal);
      if (scope.current === current) { setState({ status: 'signed-out' }); if (failure) setError(failure); }
    } catch (problem: unknown) {
      if (scope.current !== current || current.controller.signal.aborted) return;
      setState({ status: 'signed-out' });
      if (safeFailure(problem).status === 401) { if (failure) setError(failure); }
      else setError(new ApiError('session', 'This tab is signed out, but server revocation could not be confirmed. The old session may remain active until expiry.'));
    }
  }, [api]);

  useEffect(() => {
    const current: SessionScope = { controller: new AbortController(), token: null };
    scope.current = current;
    const restore = async (): Promise<void> => {
      try {
        current.token = sessionStorage.getItem(SESSION_KEY);
        if (!current.token) { setState({ status: 'signed-out' }); return; }
        const principal = await api.me(current.token, current.controller.signal);
        await accept(current, principal);
      } catch (failure: unknown) {
        if (scope.current !== current || current.controller.signal.aborted) return;
        reset('signed-out', failure instanceof ApiError ? failure : storageError());
      }
    };
    void restore();
    return () => { current.controller.abort(); scope.current?.controller.abort(); };
  }, [api, accept, reset]);

  useEffect(() => {
    if (state.status !== 'signed-in') return;
    const current = scope.current;
    const expiry = Date.parse(state.principal.expires_at);
    const check = (): void => {
      if (scope.current === current && Date.now() >= expiry) reset('signed-out', new ApiError('session', 'Your session has expired. Start a new session.'));
    };
    const timer = window.setTimeout(check, Math.max(0, Math.min(expiry - Date.now(), 2147483647)));
    window.addEventListener('focus', check);
    document.addEventListener('visibilitychange', check);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('focus', check);
      document.removeEventListener('visibilitychange', check);
    };
  }, [state, reset]);

  const login = useCallback(async (input: LoginInput): Promise<void> => {
    const current = reset('checking');
    try {
      const response = await api.login(input, current.controller.signal);
      if (scope.current !== current) return;
      current.token = response.access_token;
      const principal = await api.me(current.token, current.controller.signal);
      if (!samePrincipal(principal, response.principal)) {
        throw new ApiError('session', 'The server returned inconsistent session details. Start a new session.');
      }
      await accept(current, principal);
    } catch (failure: unknown) {
      if (scope.current !== current || current.controller.signal.aborted) return;
      const problem = safeFailure(failure);
      const token = current.token;
      const next = reset(token ? 'signing-out' : 'signed-out', problem);
      if (problem.code === 'role_disabled') setDisabledRoles([input.role]);
      if (token) await revoke(next, token, problem);
    }
  }, [api, accept, reset, revoke]);

  const logout = useCallback(async (): Promise<void> => {
    const token = scope.current?.token;
    const current = reset(token ? 'signing-out' : 'signed-out');
    if (token) await revoke(current, token);
  }, [reset, revoke]);

  const changeRole = useCallback(async (next: Role): Promise<void> => {
    setRole(next);
    await logout();
  }, [logout]);

  const refreshCapabilities = useCallback(async (): Promise<void> => {
    if (scope.current && state.status === 'signed-in') await loadCapabilities(scope.current);
  }, [loadCapabilities, state.status]);

  return <AuthContext.Provider value={{ state, role, error, capabilities, disabledRoles, login, logout, changeRole, refreshCapabilities }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('AuthProvider is required.');
  return value;
}
