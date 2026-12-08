import { test, expect, signIn, dashboard, ask, privateQuestion, record, list, text, token, origin } from '../playwright.config';

const event = { kind: 'exam', title: 'Manual browser event', provenance: 'manual', starts_at: '2030-01-08T09:00:00+05:30', ends_at: '2030-01-08T10:00:00+05:30' };

test('student denial is a durable no-op; real staff login writes and role switches erase private history', async ({ page, harness }) => {
  await signIn(page); await dashboard(page);
  expect(await page.getByRole('button', { name: 'Create manual event' }).count()).toBe(0);
  const before = record(harness.control('snapshot'));
  const bearer = await token(page);
  // Native API requests exercise real authorization; browser traffic is never intercepted.
  const denied = await page.request.post(`${origin}/api/v1/schedule`, { headers: { Authorization: `Bearer ${bearer}` }, data: event });
  expect(denied.status()).toBe(403);
  expect(record(harness.control('snapshot')).events).toEqual(before.events);
  const hidden = await page.request.get(`${origin}/api/v1/documents/BROWSER_PRIVATE/pages/2`, { headers: { Authorization: `Bearer ${bearer}` } });
  const hiddenPdf = await page.request.get(`${origin}/api/v1/documents/BROWSER_PRIVATE/file`, { headers: { Authorization: `Bearer ${bearer}` } });
  expect(hidden.status()).toBe(404); expect(hiddenPdf.status()).toBe(404);
  const student = await ask(page, privateQuestion);
  expect(text(student.text)).not.toContain('91 days');
  expect(list(student.citations).map(record).every((citation) => citation.doc_id === 'BROWSER_PUBLIC')).toBe(true);
  await page.getByRole('radio', { name: 'Faculty', exact: true }).check();
  await expect(page.getByLabel('Staff passcode', { exact: true })).toBeEnabled();
  harness.allow('/api/v1/auth/faculty', 401);
  await page.getByLabel('Staff passcode', { exact: true }).fill('wrong-browser-passcode');
  await page.getByRole('button', { name: 'Verify staff access' }).click();
  await expect(page.getByText('The staff passcode was not accepted.', { exact: true })).toBeVisible();
  expect(record(harness.control('snapshot')).events).toEqual(before.events);
  await page.getByLabel('Staff passcode', { exact: true }).fill(harness.passcode);
  await page.getByRole('button', { name: 'Verify staff access' }).click();
  await expect(page.getByRole('heading', { name: 'You’re connected.' })).toBeVisible();
  await dashboard(page);
  await page.getByLabel('New event title').fill('Manual browser event');
  await page.getByLabel('New event start').fill(event.starts_at);
  await page.getByLabel('New event end').fill(event.ends_at);
  await page.getByRole('button', { name: 'Create manual event' }).click();
  await expect(page.getByText('Manual event created by the server.', { exact: true })).toBeVisible();
  const after = list(record(harness.control('snapshot')).events).map(record);
  expect(after).toHaveLength(list(before.events).length + 1);
  expect(after.some((item) => item.title === event.title && item.version === 1)).toBe(true);
  const faculty = await ask(page, privateQuestion);
  expect(text(faculty.text)).toContain('91 days'); expect(faculty.cache_hit).toBe(false);
  const hit = await ask(page, privateQuestion); expect(hit.cache_hit).toBe(true);
  await page.getByRole('radio', { name: 'Student', exact: true }).check();
  await expect(page.getByRole('button', { name: 'Start a student session' })).toBeEnabled();
  await expect(page.getByText(/91 days/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Start a student session' }).click();
  await expect(page.getByRole('heading', { name: 'You’re connected.' })).toBeVisible();
  const other = await ask(page, privateQuestion);
  expect(text(other.text)).not.toContain('91 days');
  expect(list(other.citations).map(record).every((citation) => citation.doc_id === 'BROWSER_PUBLIC')).toBe(true);
  expect(other.cache_hit).toBe(false);
  expect(record(harness.control('snapshot')).attendance).toEqual([]);
});

for (const kind of ['expired', 'forged'] as const) {
  test(`${kind} restored bearer is rejected and cannot mutate SQLite`, async ({ page, harness }) => {
    const invalid = kind === 'expired' ? text(harness.control('expired')) : 'forged.signature.token';
    const before = record(harness.control('snapshot'));
    await page.goto('/');
    await page.evaluate((value: string) => { sessionStorage.setItem('unipulse.access-token', value); }, invalid);
    harness.allow('/api/v1/auth/me', 401);
    await page.reload();
    await expect(page.getByRole('button', { name: 'Start a student session' })).toBeEnabled();
    expect(await page.evaluate(() => sessionStorage.getItem('unipulse.access-token'))).toBeNull();
    await expect(page.getByRole('button', { name: 'Save entered counts' })).toHaveCount(0);
    const denied = await page.request.put(`${origin}/api/v1/attendance/FORGED`, { headers: { Authorization: `Bearer ${invalid}` }, data: { classes_held: 40, classes_attended: 30, expected_version: 0 } });
    expect(denied.status()).toBe(401);
    const after = record(harness.control('snapshot'));
    expect(after.attendance).toEqual(before.attendance); expect(after.events).toEqual(before.events); expect(after.sessions).toBe(before.sessions); expect(after.cache).toBe(before.cache);
  });
}

test('hostile source and event text stay inert; logout fences pending chat and revokes access', async ({ page, harness }) => {
  await signIn(page); const bearer = await token(page); await dashboard(page);
  await page.getByLabel('Schedule from').fill('2030-01-07'); await page.getByLabel('Schedule to (exclusive)').fill('2030-01-12');
  await page.getByRole('button', { name: 'Apply dates' }).click();
  await expect(page.getByText('<img src=x onerror="window.__hostile=1"> Synthetic: inert hostile text.', { exact: true }).first()).toBeVisible();
  await ask(page);
  await page.getByRole('button', { name: 'View source BROWSER_PUBLIC, page 2' }).first().click();
  await expect(page.getByRole('heading', { name: 'Synthetic: <script>window.__hostile=1</script> lab circular' })).toBeVisible();
  expect(await page.evaluate(() => Object.hasOwn(window, '__hostile'))).toBe(false);
  await expect(page.locator('main img, [role="dialog"] script')).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.getByRole('textbox', { name: 'Your question' }).fill('What is the laboratory attendance target in this synthetic corpus?');
  harness.allowAbort('/api/v1/chat');
  harness.setNetworkProfile('loopback TLS; CDP 200ms latency during pending-chat logout; unlimited bandwidth; no CPU throttle');
  const connection = await page.context().newCDPSession(page);
  await connection.send('Network.enable');
  await connection.send('Network.emulateNetworkConditions', { offline: false, latency: 200, downloadThroughput: -1, uploadThroughput: -1 });
  const sent = page.waitForRequest((request) => request.url().endsWith('/api/v1/chat'));
  await page.getByRole('button', { name: 'Send question' }).click(); await sent;
  await expect(page.getByRole('button', { name: 'Cancel request' })).toBeVisible();
  await page.getByRole('button', { name: 'Sign out', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Start a student session' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Your question' })).toHaveCount(0);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await page.evaluate(() => sessionStorage.getItem('unipulse.access-token'))).toBeNull();
  const revoked = await page.request.get(`${origin}/api/v1/auth/me`, { headers: { Authorization: `Bearer ${bearer}` } }); expect(revoked.status()).toBe(401);
  expect(record(harness.control('snapshot')).revoked).toBe(1);
  expect(record(harness.control('snapshot')).attendance).toEqual([]);
});


test('a real ACL narrowing invalidates old citations without a public PDF fallback', async ({ page, harness }) => {
  await signIn(page); await ask(page);
  await page.getByRole('button', { name: 'View source BROWSER_PUBLIC, page 2' }).first().click();
  await expect(page.getByRole('button', { name: 'Recheck source' })).toBeVisible();
  const before = record(harness.control('snapshot'));
  expect(before.cache).toBe(1);
  harness.control('hide-public');
  const changed = record(harness.control('snapshot'));
  expect(changed.generation).toBe(Number(before.generation) + 1); expect(changed.cache).toBe(0);
  expect(list(changed.documents).map(record).find((item) => item.doc_id === 'BROWSER_PUBLIC')).toMatchObject({ version: 2, allowed_roles: '["faculty"]' });
  harness.allow('/api/v1/documents/BROWSER_PUBLIC/pages/2', 404);
  await page.getByRole('button', { name: 'Recheck source' }).click();
  await expect(page.getByText('Source unavailable in this session. It may have been hidden or deleted. Ask again.', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Open private PDF' })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page.getByText("This answer's source changed or is unavailable. Ask again.", { exact: true })).toBeVisible();
  const answer = await ask(page);
  expect(answer.text).toBe('Not specified in indexed circulars.'); expect(answer.citations).toEqual([]);
  const denied = await page.request.get(`${origin}/api/v1/documents/BROWSER_PUBLIC/file`, { headers: { Authorization: `Bearer ${await token(page)}` } });
  expect(denied.status()).toBe(404); expect(record(harness.control('snapshot')).attendance).toEqual([]);
});

test('profile ingress uses built assets, exact cache policies and guarded backend routes', async ({ page }, testInfo) => {
  const response = await page.goto('/');
  if (!response) throw new Error('Missing document response');
  expect(response.headers()['cache-control']).toContain('no-cache');
  const assets = await page.locator('script[src], link[rel="stylesheet"]').evaluateAll((items) => items.map((item) => item.getAttribute(item.tagName === 'SCRIPT' ? 'src' : 'href')));
  expect(assets.length).toBeGreaterThanOrEqual(2);
  for (const path of assets) {
    if (!path) throw new Error('Missing built asset path');
    expect(path).toMatch(/^\/assets\/[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(js|css)$/);
    const asset = await page.request.get(path);
    expect(asset.status()).toBe(200);
    expect(asset.headers()['cache-control']).toMatch(/^public,\s*max-age=31536000,\s*immutable$/);
  }
  if (process.env.E2E_USE_EXISTING_SERVER === '1') {
    const csp = response.headers()['content-security-policy'];
    expect(csp).toContain(`connect-src 'self' ${origin};`);
    expect(csp).not.toMatch(/unsafe-inline|unsafe-eval|connect-src[^;]*\*/);
    expect(response.headers()['x-content-type-options']).toBe('nosniff');
    expect(response.headers()['x-frame-options']).toBe('DENY');
    for (const path of ['/api/unknown', '/mcp/unknown', '/webhooks/unknown', '/health/unknown', '/assets/missing.js']) {
      const missing = await page.request.get(path);
      expect(missing.status()).toBe(404);
      expect(missing.headers()['cache-control'] ?? '').not.toContain('immutable');
      expect(await missing.text()).not.toContain('<div id="root">');
      if (!path.startsWith('/assets/')) expect(missing.headers()['cache-control']).toContain('no-store');
    }
    const fallback = await page.request.get('/browser-route');
    expect(fallback.status()).toBe(200);
    expect(fallback.headers()['cache-control']).toBe('no-cache');
    expect(await fallback.text()).toContain('<div id="root">');
  }
  await testInfo.attach('ingress-profile.json', { body: JSON.stringify({ origin, packaged: process.env.E2E_USE_EXISTING_SERVER === '1', assets, csp: response.headers()['content-security-policy'] ?? null }), contentType: 'application/json' });
});
