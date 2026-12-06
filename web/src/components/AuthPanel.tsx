import { useId } from 'react';
import type { SubmitEvent, ReactNode } from 'react';
import { useAuth } from '../auth';
import type { LoginInput, Role } from '../types';
import { StatusPanel } from './StatusPanel';

const roles: readonly { role: Role; label: string }[] = [
  { role: 'student', label: 'Student' }, { role: 'cr', label: 'Class representative' }, { role: 'faculty', label: 'Faculty' },
];

export function AuthPanel(): ReactNode {
  const auth = useAuth();
  const id = useId();
  const busy = auth.state.status === 'checking' || auth.state.status === 'signing-out';
  const disabled = auth.disabledRoles.includes(auth.role);
  const submit = (event: SubmitEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const form = event.currentTarget;
    const passcode = new FormData(form).get('passcode');
    const cohort = { branch: 'CSE_AIML', semester: 3 } satisfies LoginInput['payload'];
    const input: LoginInput = auth.role === 'student'
      ? { role: 'student', payload: cohort }
      : { role: auth.role, payload: { ...cohort, passcode: typeof passcode === 'string' ? passcode : '' } };
    form.reset();
    void auth.login(input);
  };
  return <section className="surface auth-panel" aria-labelledby={`${id}-title`}>
    <div className="section-label"><span className="dot" /> YOUR SESSION</div>
    <h2 id={`${id}-title`}>{auth.state.status === 'signed-in' ? 'You’re connected.' : 'Find your place.'}</h2>
    <p className="muted">CSE · Artificial Intelligence &amp; Machine Learning <span className="cohort-tag">Semester 3</span></p>
    <fieldset className="role-picker">
      <legend>Choose how to sign in</legend>
      {roles.map(({ role, label }) => <label key={role} className={auth.role === role ? 'role-choice selected' : 'role-choice'}>
        <input type="radio" name={`${id}-role`} value={role} checked={auth.role === role} onChange={() => { void auth.changeRole(role); }} />
        <span>{label}{auth.disabledRoles.includes(role) ? ' · disabled' : ''}</span>
      </label>)}
    </fieldset>
    {auth.state.status === 'signed-in' ? <div className="session-details">
      <p>Verified role <strong>{auth.state.principal.role === 'cr' ? 'Class representative' : auth.state.principal.role}</strong></p>
      <p>Session ends <time dateTime={auth.state.principal.expires_at}>{new Date(auth.state.principal.expires_at).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })} IST</time></p>
      <button className="primary-button" type="button" onClick={() => { void auth.logout(); }}>Sign out</button>
    </div> : <form onSubmit={submit} aria-busy={busy}>
      {auth.role !== 'student' && <div className="field" key={auth.role}>
        <label htmlFor={`${id}-passcode`}>Staff passcode</label>
        <input id={`${id}-passcode`} name="passcode" type="password" autoComplete="off" required minLength={12} maxLength={128} disabled={busy || disabled} aria-describedby={`${id}-staff-note`} />
        <p id={`${id}-staff-note`} className="field-note">Use the passcode provided by your campus operator. Access is verified by the server.</p>
      </div>}
      <button className="primary-button" type="submit" disabled={busy || disabled}>{busy ? 'Verifying session…' : disabled ? 'Staff login disabled' : auth.role === 'student' ? 'Start a student session' : 'Verify staff access'}<span aria-hidden="true">↗</span></button>
    </form>}
    {busy && <StatusPanel kind="loading" title={auth.state.status === 'signing-out' ? 'Closing the previous session…' : 'Verifying with the server…'} />}
    {auth.error && <StatusPanel kind="error" title={auth.error.message}>{auth.error.retryAfter !== null && <p>Try again in {auth.error.retryAfter} seconds.</p>}</StatusPanel>}
    <div className="guest-note"><span aria-hidden="true">↳</span><p>A student session is a private guest identity, not proof of enrollment. If it expires or is lost, you’ll need a new identity; previous attendance cannot be recovered through it.</p></div>
  </section>;
}
