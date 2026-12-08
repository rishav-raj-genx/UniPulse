import AxeBuilder from '@axe-core/playwright';
import { test, expect, signIn, dashboard, ask } from '../playwright.config';

test('signed-out shell sends no protected requests and meets automated contrast checks', async ({ page }, testInfo) => {
  const protectedRequests: string[] = [];
  page.on('request', (request) => { if (new URL(request.url()).pathname.startsWith('/api/v1/')) protectedRequests.push(request.method()); });
  const navigation = await page.goto('/');
  expect(navigation?.headers()['cache-control']).toBe('no-cache');
  for (const asset of await page.locator('script[src], link[rel=stylesheet]').evaluateAll((elements) => elements.map((element) => element.getAttribute('src') ?? element.getAttribute('href')).filter((value): value is string => value !== null))) {
    const response = await page.request.get(asset);
    expect(response.headers()['cache-control']?.split(',').map((value) => value.trim())).toEqual(['public', 'max-age=31536000', 'immutable']);
  }
  await expect(page.getByRole('button', { name: 'Start a student session' })).toBeEnabled();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
  await page.keyboard.press('Enter');
  expect(await page.evaluate(() => document.activeElement?.id)).toBe('main');
  const audit = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  await testInfo.attach('axe-signed-out.json', { body: JSON.stringify(audit), contentType: 'application/json' });
  expect(audit.violations).toEqual([]);
  expect(protectedRequests).toEqual([]);
});

for (const width of [320, 375, 768, 1440]) {
  test(`keyboard, axe and viewport at ${String(width)}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 1000 });
    await page.goto('/');
    await page.keyboard.press('Tab');
    await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
    await page.keyboard.press('Enter');
    expect(await page.evaluate(() => document.activeElement?.id)).toBe('main');
    const signedOut = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
    expect(signedOut.violations).toEqual([]);
    await signIn(page); await dashboard(page);
    await page.getByLabel('Course ID', { exact: true }).fill('ACCESSIBLE');
    await page.getByLabel('Classes held', { exact: true }).fill('40'); await page.getByLabel('Classes attended', { exact: true }).fill('30');
    await page.getByRole('button', { name: 'Save entered counts' }).click();
    await expect(page.getByRole('button', { name: 'Edit ACCESSIBLE' })).toBeVisible();
    await expect(page.getByText('Radar needs at least three courses with held classes. The table shows every saved course.', { exact: true })).toBeVisible();
    await expect(page.getByRole('img', { name: /Attendance percentage radar/ })).toHaveCount(0);
    for (const [course, attended] of [['ACCESSIBLE_LAB', '32'], ['ACCESSIBLE_AI', '29']] as const) {
      await page.getByRole('button', { name: 'Start another course' }).click();
      await page.getByLabel('Course ID', { exact: true }).fill(course);
      await page.getByLabel('Classes held', { exact: true }).fill('40');
      await page.getByLabel('Classes attended', { exact: true }).fill(attended);
      await page.getByRole('button', { name: 'Save entered counts' }).click();
      await expect(page.getByRole('button', { name: `Edit ${course}` })).toBeVisible();
    }
    await expect(page.getByRole('img', { name: /Attendance percentage radar/ })).toBeVisible();

    await page.getByLabel('Schedule from').fill('2030-01-07'); await page.getByLabel('Schedule to (exclusive)').fill('2030-01-12');
    await page.getByRole('button', { name: 'Apply dates' }).click();
    await expect(page.getByRole('heading', { name: '3 schedule conflicts' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const smallControls = await page.locator('button:visible, input:not([type="radio"]):not([type="checkbox"]):visible, select:visible, textarea:visible').evaluateAll((elements) => elements.filter((element) => element.getBoundingClientRect().height < 44 || element.getBoundingClientRect().width < 44).map((element) => element.getAttribute('aria-label') ?? element.textContent));
    expect(smallControls).toEqual([]);
    await page.screenshot({ path: testInfo.outputPath(`dashboard-${String(width)}.png`), fullPage: true });
    await page.getByRole('region', { name: 'Attendance, with context.' }).screenshot({ path: testInfo.outputPath(`attendance-${String(width)}.png`) });
    const dashboardAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
    await testInfo.attach('axe-dashboard.json', { body: JSON.stringify(dashboardAxe), contentType: 'application/json' });
    expect(dashboardAxe.violations).toEqual([]);
    await ask(page);
    const source = page.getByRole('button', { name: 'View source BROWSER_PUBLIC, page 2' }).first();
    await source.focus(); await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog', { name: 'Authorized source' });
    await expect(dialog.getByRole('button', { name: 'Open private PDF' })).toBeEnabled();
    await expect(dialog.getByRole('button', { name: 'Close source' })).toBeFocused();
    await page.keyboard.press('Shift+Tab'); await expect(dialog.getByRole('button', { name: 'Recheck source' })).toBeFocused();
    await page.keyboard.press('Tab'); await expect(dialog.getByRole('button', { name: 'Close source' })).toBeFocused();
    expect(await page.locator('#root').getAttribute('inert')).toBe('');
    expect(await dialog.evaluate((element) => { const bounds = element.getBoundingClientRect(); return bounds.left >= 0 && bounds.right <= innerWidth && bounds.height <= innerHeight; })).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const sourceAxe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
    await testInfo.attach('axe-source.json', { body: JSON.stringify(sourceAxe), contentType: 'application/json' });
    expect(sourceAxe.violations).toEqual([]);
    await dialog.screenshot({ path: testInfo.outputPath(`source-${String(width)}.png`) });
    await page.keyboard.press('Escape'); await expect(dialog).toHaveCount(0); await expect(source).toBeFocused();
    await expect(page.getByRole('textbox', { name: 'Your question' })).toBeEnabled();
  });
}
