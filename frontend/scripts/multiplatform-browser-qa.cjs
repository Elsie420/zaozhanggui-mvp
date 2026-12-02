/* Local Mock acceptance; modifies only demo sync revisions, never Live data.
 * ZZG_TEST_ORIGIN defaults to http://localhost:7860. Supply owner/admin
 * credentials through ZZG_TEST_LOGIN/PASSWORD and ZZG_ADMIN_LOGIN/PASSWORD.
 */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('C:/Users/L/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const origin = process.env.ZZG_TEST_ORIGIN || 'http://localhost:7860';
const output = path.resolve(__dirname, '../../docs/qa');
const platforms = [['DOUYIN_LIFE', '抖音生活服务'], ['MEITUAN_CATERING', '美团餐饮到店'], ['TAOBAO_SHANGOU_INSTORE', '淘宝闪购到店']];
const report = { origin, started_at: new Date().toISOString(), steps: [], screenshots: [], errors: [], result: 'running' };
let browser;
async function step(name, work) {
  await work(); report.steps.push({ name, result: 'passed' }); process.stdout.write(`PASS ${name}\n`);
}
async function capture(page, name) {
  const dimensions = await page.evaluate(() => ({ viewport: innerWidth, width: document.documentElement.scrollWidth }));
  assert.ok(dimensions.width <= dimensions.viewport + 1, `Horizontal overflow: ${JSON.stringify(dimensions)}`);
  await page.screenshot({ path: path.join(output, `${name}.png`), animations: 'disabled' });
  report.screenshots.push({ name: `${name}.png`, ...dimensions });
}
async function open(viewport) {
  const context = await browser.newContext({ viewport, locale: 'zh-CN', reducedMotion: 'reduce' });
  const page = await context.newPage(); page.setDefaultTimeout(20000);
  page.on('pageerror', error => report.errors.push(error.message));
  page.on('console', item => { if (item.type() === 'error' && !/status of 401/.test(item.text())) report.errors.push(item.text()); });
  page.on('response', response => {
    const url = new URL(response.url());
    if (response.status() >= 400 && !(url.pathname === '/api/v1/auth/me' && response.status() === 401)) report.errors.push(`${response.status()} ${url.pathname}`);
    assert.ok(!url.pathname.includes('/reports/fusion:'), 'Evidence must use a persisted single-platform report ID');
  });
  page.on('requestfailed', request => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') report.errors.push(`${new URL(request.url()).pathname}: ${request.failure()?.errorText}`); });
  return page;
}
async function login(page, admin = false) {
  const loginName = process.env[admin ? 'ZZG_ADMIN_LOGIN' : 'ZZG_TEST_LOGIN'];
  const password = process.env[admin ? 'ZZG_ADMIN_PASSWORD' : 'ZZG_TEST_PASSWORD'];
  assert.ok(loginName && password, 'Credentials must be supplied through environment');
  await page.goto(origin);
  await page.locator('#login-name').fill(loginName); await page.locator('#login-password').fill(password);
  await page.locator('form').getByRole('button', { name: /^(登录|进入经营工作台)$/ }).click();
  await page.getByRole('heading', { name: admin ? '运行状态' : '经营概览', exact: false }).waitFor();
}
async function nav(page, label) {
  const selector = page.viewportSize().width < 800 ? '.mobile-nav' : '.desktop-nav';
  await page.locator(selector).getByRole('button', { name: new RegExp(`^${label}`) }).click();
}
async function choose(page, label) {
  const response = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/reports/latest');
  await page.locator('.scope-toolbar').getByRole('button', { name: label, exact: true }).click();
  await response; await page.locator('.metric-card').first().waitFor();
}
async function main() {
  await fs.mkdir(output, { recursive: true });
  browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true });
  const desktop = await open({ width: 1440, height: 960 });
  await step('owner login defaults to ALL + MOCK with three persisted platform reports', async () => {
    await login(desktop); await desktop.locator('.metric-card').first().waitFor();
    assert.equal(await desktop.locator('.scope-toolbar .tabs button.active').innerText(), '全部平台');
    assert.equal(await desktop.getByLabel('数据模式').inputValue(), 'MOCK');
    const data = await (await desktop.request.get(`${origin}/api/v1/reports/latest?platform=ALL&mode=MOCK`)).json();
    assert.equal(data.platform_breakdown.length, 3);
    assert.equal(data.metrics.paid_sales_fen.value, 31600); assert.equal(data.metrics.paid_sales_fen.quality, 'PARTIAL');
    assert.equal(await desktop.locator('.platform-watermarks article').count(), 3);
    await capture(desktop, 'multiplatform-desktop-overview');
  });
  await step('fusion evidence chooses persisted platform reports including partial coverage', async () => {
    await desktop.locator('.metric-card').filter({ hasText: '有效核销券数' }).click();
    const drawer = desktop.getByRole('dialog');
    const picker = drawer.getByLabel('证据来源平台');
    assert.equal(await picker.locator('option').count(), 3);
    for (const [platform, label] of platforms) {
      const value = await picker.locator('option').filter({ hasText: label }).getAttribute('value');
      if (await picker.inputValue() !== value) {
        const response = desktop.waitForResponse(r => new URL(r.url()).pathname === `/api/v1/reports/${value}/evidence`);
        await picker.selectOption(value); assert.equal((await response).status(), 200);
      }
      await drawer.getByText('数据覆盖与来源范围', { exact: true }).waitFor();
      if (platform === 'TAOBAO_SHANGOU_INSTORE') {
        await drawer.getByRole('button', { name: /^到店账单/ }).waitFor();
        await drawer.getByText('金额单位未确认，不计入支付/核销指标。', { exact: true }).waitFor();
        assert.equal(await drawer.locator('.data-table tbody tr').count(), 3);
        assert.ok((await drawer.locator('.data-table').innerText()).includes('账单销售价（原值）'));
        assert.ok(!(await drawer.locator('.data-table').innerText()).includes('¥'));
      }
    }
    await capture(desktop, 'multiplatform-desktop-evidence');
    await drawer.getByRole('button', { name: '关闭抽屉' }).click();
  });
  await step('each platform filters reports and persisted products with pricing gates', async () => {
    for (const [platform, label] of platforms) {
      await choose(desktop, label); assert.equal(await desktop.locator('.platform-watermarks article').count(), 1);
      await nav(desktop, '套餐草稿'); await desktop.locator('.product-card').first().waitFor();
      const products = await (await desktop.request.get(`${origin}/api/v1/products?platform=${platform}&mode=MOCK`)).json();
      assert.ok(products.length > 0); assert.ok(products.every(p => p.platform === platform));
      if (platform !== 'DOUYIN_LIFE') {
        const actions = desktop.getByRole('button', { name: '运行测算', exact: true });
        for (let i = 0; i < await actions.count(); i++) assert.ok(await actions.nth(i).isDisabled());
      }
      await nav(desktop, '经营首页');
    }
    await choose(desktop, '全部平台');
  });
  await step('sync ALL creates independent tasks and preserves group across page changes', async () => {
    const started = [];
    const listener = async response => {
      if (new URL(response.url()).pathname === '/api/v1/reports/sync' && response.request().method() === 'POST') started.push(await response.json());
    };
    desktop.on('response', listener);
    await desktop.getByRole('button', { name: '同步全部平台', exact: true }).click();
    await desktop.getByRole('region', { name: '各平台同步进度' }).waitFor();
    await nav(desktop, '套餐草稿'); await nav(desktop, '经营首页');
    await desktop.waitForFunction(() => [...document.querySelectorAll('.sync-group-row')].length === 3 && [...document.querySelectorAll('.sync-group-row')].every(e => /已完成|部分完成|部分成功|部分交付/.test(e.textContent)), null, { timeout: 60000 });
    desktop.off('response', listener); assert.equal(started.length, 3);
    for (const task of started) {
      const current = await (await desktop.request.get(`${origin}/api/v1/tasks/${task.task_id}`)).json();
      assert.ok(['succeeded', 'partial'].includes(current.status));
    }
    await capture(desktop, 'multiplatform-desktop-sync');
  });
  await step('three platform connections stay separate and Live remains gated', async () => {
    await nav(desktop, '商家连接');
    assert.equal(await desktop.locator('.platform-connection-cards button').count(), 3);
    for (const [,label] of platforms) {
      await desktop.locator('.platform-connection-cards').getByRole('button', { name: new RegExp(label) }).click();
      assert.ok(await desktop.getByRole('button', { name: '切换为真实数据' }).isDisabled());
    }
    await capture(desktop, 'multiplatform-desktop-connections');
    await nav(desktop, '经营首页');
    await desktop.getByLabel('数据模式').selectOption('LIVE');
    await desktop.locator('.metrics-grid').waitFor({ state: 'detached' });
    assert.equal(await desktop.locator('.metric-card').count(), 0);
    await desktop.getByLabel('数据模式').selectOption('MOCK'); await desktop.locator('.metric-card').first().waitFor();
    await desktop.reload(); await desktop.locator('.metric-card').first().waitFor();
  });
  const mobile = await open({ width: 390, height: 844 });
  await step('mobile fused overview, evidence, products and connections fit viewport', async () => {
    await login(mobile); await mobile.locator('.metric-card').first().waitFor();
    await capture(mobile, 'multiplatform-mobile-overview');
    await mobile.locator('.metric-card').first().click(); await mobile.getByLabel('证据来源平台').waitFor();
    await capture(mobile, 'multiplatform-mobile-evidence'); await mobile.getByRole('button', { name: '关闭抽屉' }).click();
    await nav(mobile, '套餐草稿'); await mobile.locator('.product-card').first().waitFor(); await capture(mobile, 'multiplatform-mobile-products');
    await nav(mobile, '商家连接'); await capture(mobile, 'multiplatform-mobile-connections');
  });
  await step('admin has read-only healthy runtime page', async () => {
    const admin = await open({ width: 1366, height: 900 }); await login(admin, true);
    const status = await (await admin.request.get(`${origin}/api/v1/admin/status`)).json();
    assert.equal(status.status, 'ok'); assert.ok(status.database && status.migration && status.worker);
    await capture(admin, 'multiplatform-admin-status');
  });
  await step('no unexpected browser or API errors', async () => assert.deepEqual(report.errors, []));
  report.result = 'passed';
}
main().catch(error => { report.result = 'failed'; report.failure = error.message; process.stderr.write(`${error.stack}\n`); process.exitCode = 1; })
  .finally(async () => { report.finished_at = new Date().toISOString(); await fs.mkdir(output, { recursive: true }); await fs.writeFile(path.join(output, 'multiplatform-browser-report.json'), JSON.stringify(report, null, 2)); if (browser) await browser.close(); });
