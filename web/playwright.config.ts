import { defineConfig, test as base, expect } from '@playwright/test';
import type { Page, Response } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cpus, platform, release, totalmem } from 'node:os';

const root = resolve(import.meta.dirname, '..');
const existing = process.env.E2E_USE_EXISTING_SERVER === '1';
const selected = process.env.E2E_BASE_URL;
if (existing !== (selected !== undefined)) throw new Error('Existing-server mode requires an explicit origin.');
export const origin = selected ?? 'https://127.0.0.1:4173';
if (existing && origin !== 'http://127.0.0.1:8080') throw new Error('Only the owned loopback Caddy profile is permitted.');
export const question = 'What is the synthetic laboratory attendance target?';
export const privateQuestion = 'What is the confidential fellowship deadline?';
interface ExpectedFailure { path: string; status: number; used: boolean }
export interface Harness {
  passcode: string;
  control: (action: string, argument?: string) => unknown;
  allow: (path: string, status: number) => void;
  allowAbort: (path: string) => void;
  setNetworkProfile: (profile: string) => void;
}
function object(value: unknown): value is Record<string, unknown> { return typeof value === 'object' && value !== null && !Array.isArray(value); }
export function record(value: unknown): Record<string, unknown> { if (!object(value)) throw new Error('Invalid harness object'); return value; }
export function list(value: unknown): unknown[] { if (!Array.isArray(value)) throw new Error('Invalid harness list'); return value; }
export function text(value: unknown): string { if (typeof value !== 'string') throw new Error('Invalid harness text'); return value; }
export async function token(page: Page): Promise<string> {
  const result = await page.evaluate(() => sessionStorage.getItem('unipulse.access-token'));
  if (!result) throw new Error('Missing real issued token');
  return result;
}
export async function signIn(page: Page): Promise<void> {
  await page.goto('/');
  await page.getByRole('button', { name: 'Start a student session' }).click();
  await expect(page.getByRole('heading', { name: 'You’re connected.' })).toBeVisible();
  await expect(page.getByText('Local search model', { exact: true })).toBeVisible();
}
export async function dashboard(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Open attendance & schedule' }).click();
  await expect(page.getByRole('button', { name: 'Save entered counts' })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Download .ics' })).toBeEnabled();
}
export async function ask(page: Page, prompt = question): Promise<Record<string, unknown>> {
  if (await page.getByRole('button', { name: 'Open cited chat' }).count()) await page.getByRole('button', { name: 'Open cited chat' }).click();
  await page.getByRole('textbox', { name: 'Your question' }).fill(prompt);
  const response = page.waitForResponse((item) => item.url().endsWith('/api/v1/chat') && item.request().method() === 'POST');
  await page.getByRole('button', { name: 'Send question' }).click();
  const result = await response;
  expect(result.status()).toBe(200);
  return record(await result.json() as unknown);
}

export const test = base.extend<{ harness: Harness }>({
  harness: [async ({ page, context, browser }, runTest, testInfo) => {
    const statePath = process.env.UNIPULSE_SMOKE_STATE;
    if (existing && !statePath) throw new Error('Owned container state descriptor required.');
    const descriptor = record(JSON.parse(readFileSync(existing && statePath ? statePath : resolve(root, 'web/playwright-report/harness.json'), 'utf8')) as unknown);
    const folder = text(descriptor.folder);
    const control = (action: string, argument?: string): unknown => JSON.parse(execFileSync('uv', ['run', '--no-sync', 'python', 'tests/conftest.py', '--e2e-control', folder, action, ...(argument ? [argument] : [])], { cwd: root, encoding: 'utf8' })) as unknown;
    control('reset');
    const secret = record(JSON.parse(readFileSync(resolve(folder, 'secrets.json'), 'utf8')) as unknown);
    const expected: ExpectedFailure[] = [];
    const problems: string[] = [];
    const failedRequests: { path: string; failure: string }[] = [];
    const consoles: { message: string; url: string }[] = [];
    const expectedUrls = new Set<string>();
    const abortPaths = new Set<string>();
    let requests = 0;
    let networkProfile = 'loopback TLS; no throttling; warmed real cached BGE CPU weights; fresh browser context';
    const response = (item: Response): void => {
      if (item.status() < 400) return;
      const path = new URL(item.url()).pathname;
      const negative = expected.find((entry) => !entry.used && entry.path === path && entry.status === item.status());
      if (negative) { negative.used = true; expectedUrls.add(item.url()); }
      else problems.push(`Unexpected HTTP ${String(item.status())} ${path}`);
    };
    const observe = (view: Page): void => {
      view.on('pageerror', (error) => { problems.push(error.message); });
      view.on('console', (message) => { if (message.type() === 'error') consoles.push({ message: message.text(), url: message.location().url }); });
      view.on('response', response);
      view.on('request', (request) => {
        requests++;
        const url = new URL(request.url());
        if (['http:', 'https:'].includes(url.protocol) && url.origin !== origin) problems.push(`Nonloopback request: ${url.origin}`);
      });
      view.on('requestfailed', (request) => {
        const failure = request.failure()?.errorText ?? 'unknown';
        failedRequests.push({ path: new URL(request.url()).pathname, failure });
      });
    };
    observe(page); context.on('page', observe);
    try {
      await runTest({ passcode: text(secret.passcode), control, setNetworkProfile: (profile) => { networkProfile = profile; }, allowAbort: (path) => { abortPaths.add(path); }, allow: (path, status) => { expected.push({ path, status, used: false }); } });
    } finally {
      // Chromium may hand a PDF Blob to its viewer before its exact URL is observable.
      for (const request of failedRequests) {
        if (request.failure !== 'net::ERR_ABORTED' || !abortPaths.has(request.path)) problems.push(`Failed request: ${request.path}: ${request.failure}`);
      }
      for (const message of consoles) {
        if (!(message.message.startsWith('Failed to load resource:') && expectedUrls.has(message.url))) problems.push(`Console: ${message.message}`);
      }
      await testInfo.attach('durable-state.json', { body: JSON.stringify(control('snapshot'), null, 2), contentType: 'application/json' });
      await testInfo.attach('browser-profile.json', { body: JSON.stringify({ browser: browser.version(), platform: platform(), release: release(), cpu: cpus()[0]?.model, cores: cpus().length, memoryBytes: totalmem(), network: networkProfile, browserRequests: requests, expectedCancellations: failedRequests.filter((request) => request.failure === 'net::ERR_ABORTED' && abortPaths.has(request.path)), expectedNegativeResponses: expected, unexpected: problems }, null, 2), contentType: 'application/json' });
      expect(problems).toEqual([]);
      expect(expected.filter((entry) => !entry.used)).toEqual([]);
    }
  }, { auto: true }],
});
export { expect };

export default defineConfig({
  testDir: './e2e', fullyParallel: false, workers: 1, retries: 0,
  timeout: 45_000, expect: { timeout: 8000 }, forbidOnly: true,
  reporter: [['list'], ['html', { open: 'never' }], ['json', { outputFile: 'playwright-report/results.json' }]],
  use: { baseURL: origin, browserName: 'chromium', ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1000 }, locale: 'en-IN', timezoneId: 'Asia/Kolkata', reducedMotion: 'reduce', trace: 'off', screenshot: 'only-on-failure' },
  ...(existing ? {} : { webServer: {
    command: 'uv run --no-sync python tests/conftest.py --e2e-server', cwd: root,
    url: `${origin}/health/ready`, ignoreHTTPSErrors: true, reuseExistingServer: false,
    timeout: 120_000, gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 },
  } }),
});
