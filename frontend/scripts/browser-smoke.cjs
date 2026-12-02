/* Run against the isolated acceptance server only:
 *   $env:ZZG_TEST_LOGIN = '...'; $env:ZZG_TEST_PASSWORD = '...'
 *   node frontend/scripts/browser-smoke.cjs
 * Uses the bundled Playwright runtime and installed Edge; downloads no packages.
 */
'use strict';

const fs = require('node:fs/promises');
const path = require('node:path');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');

const ORIGIN = process.env.ZZG_TEST_ORIGIN || 'http://localhost:7861';
const OUTPUT = path.resolve(__dirname, '../../docs/qa');
const PLAYWRIGHT = 'C:/Users/L/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright';
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const credentials = { login: process.env.ZZG_TEST_LOGIN, password: process.env.ZZG_TEST_PASSWORD };
const report = { started_at: new Date().toISOString(), origin: ORIGIN, steps: [], screenshots: [], layouts: [], console_errors: [], page_errors: [], request_failures: [], http_errors: [], result: 'running' };
const expectedHttpErrors = [];
const contexts = [];
let browser;

function safeUrl(value) {
  const url = new URL(value);
  return `${url.origin}${url.pathname}`;
}

async function step(name, work, recordDetails = true) {
  const started = Date.now();
  try {
    const details = await work();
    report.steps.push({ name, result: 'passed', elapsed_ms: Date.now() - started, ...(details && recordDetails ? { details } : {}) });
    process.stdout.write(`PASS ${name}\n`);
    return details;
  } catch (error) {
    report.steps.push({ name, result: 'failed', elapsed_ms: Date.now() - started, error: error.message });
    throw error;
  }
}

async function capture(page, name) {
  const filename = `${name}.png`;
  await page.screenshot({ path: path.join(OUTPUT, filename), fullPage: false, animations: 'disabled' });
  report.screenshots.push(filename);
  const layout = await page.evaluate(() => ({
    viewport: window.innerWidth,
    width: document.documentElement.scrollWidth,
    offenders: [...document.querySelectorAll('body *')].filter(element => {
      const rect = element.getBoundingClientRect();
      return rect.width && (rect.right > window.innerWidth + 1 || rect.left < -1) && !element.closest('.table-scroll');
    }).slice(0, 12).map(element => ({ tag: element.tagName, class: String(element.className).slice(0, 120), right: Math.round(element.getBoundingClientRect().right), left: Math.round(element.getBoundingClientRect().left) })),
  }));
  report.layouts.push({ screenshot: filename, ...layout });
  assert.ok(layout.width <= layout.viewport + 1, `Horizontal page overflow in ${filename}: ${layout.width}px / ${layout.viewport}px`);
}

async function newPage(viewport) {
  const context = await browser.newContext({ viewport, locale: 'zh-CN', acceptDownloads: true, reducedMotion: 'reduce' });
  contexts.push(context);
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  page.setDefaultNavigationTimeout(30000);
  page.on('console', message => {
    if (message.type() === 'error') report.console_errors.push({ text: message.text(), location: { url: safeUrl(message.location().url || ORIGIN), line: message.location().lineNumber } });
  });
  page.on('pageerror', error => report.page_errors.push(error.message));
  page.on('requestfailed', request => report.request_failures.push({ method: request.method(), url: safeUrl(request.url()), error: request.failure()?.errorText }));
  page.on('response', response => {
    if (response.status() >= 400) {
      const item = { method: response.request().method(), url: safeUrl(response.url()), status: response.status() };
      if (item.url === `${ORIGIN}/api/v1/auth/me` && item.status === 401) expectedHttpErrors.push(item);
      else report.http_errors.push(item);
    }
  });
  return page;
}

async function login(page, label) {
  await page.goto(ORIGIN, { waitUntil: 'domcontentloaded' });
  await page.locator('#login-name').waitFor();
  await capture(page, `${label}-login`);
  await page.locator('#login-name').fill(credentials.login);
  await page.locator('#login-password').fill(credentials.password);
  const responsePromise = page.waitForResponse(response => response.url() === `${ORIGIN}/api/v1/auth/login` && response.request().method() === 'POST');
  await page.locator('form').getByRole('button', { name: /^(登录|进入经营工作台)$/ }).click();
  const response = await responsePromise;
  assert.equal(response.status(), 200, 'Login should succeed');
  const session = await response.json();
  assert.ok(session.csrf_token, 'Login must return a CSRF token');
  await page.getByRole('heading', { name: '经营概览' }).waitFor();
  await page.locator('.scope-toolbar').getByRole('button', { name: '抖音生活服务', exact: true }).click();
  await page.locator('.metric-card').first().waitFor();
  return session;
}

async function navigate(page, label) {
  const nav = page.viewportSize().width < 800 ? '.mobile-nav' : '.desktop-nav';
  await page.locator(nav).getByRole('button', { name: new RegExp(`^${label}`) }).click();
}

async function runTask(page, endpoint, trigger, terminal = 'succeeded') {
  const responsePromise = page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1${endpoint}` && response.request().method() === 'POST');
  await trigger();
  const response = await responsePromise;
  assert.ok(response.ok(), `Task start ${endpoint}: HTTP ${response.status()}`);
  const task = await response.json();
  assert.equal(typeof task.task_id, 'string');
  let result;
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline) {
    const current = await page.request.get(`${ORIGIN}/api/v1/tasks/${encodeURIComponent(task.task_id)}`);
    assert.equal(current.status(), 200);
    result = await current.json();
    if (['succeeded', 'partial', 'failed', 'blocked', 'cancelled', 'timed_out'].includes(result.status)) break;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  assert.equal(result.status, terminal, `${endpoint}: ${JSON.stringify(result.error || result.result)}`);
  if (endpoint === '/reports/sync') {
    await page.getByRole('region', { name: '各平台同步进度' }).getByRole('button', { name: '详情', exact: true }).click();
  }
  const drawer = page.getByRole('dialog', { name: '小灶正在帮你处理' });
  if (terminal === 'succeeded' || terminal === 'partial') {
    await drawer.getByRole('button', { name: '查看处理结果' }).click({ timeout: 20000 });
  } else {
    await drawer.getByRole('button', { name: '重新发起操作' }).waitFor();
    await drawer.getByRole('button', { name: '关闭抽屉' }).click();
  }
  return { task_id: task.task_id, status: result.status };
}

async function checkMetrics(page) {
  const expected = [['支付销售额', '¥316.00元'], ['支付订单数', '6单'], ['有效核销金额', '¥214.00元']];
  for (const [label, value] of expected) {
    const card = page.locator('.metric-card').filter({ has: page.locator('.metric-top').getByText(label, { exact: true }) });
    await card.waitFor();
    assert.equal((await card.locator('.metric-number').innerText()).replace(/\s/g, ''), value);
  }
  assert.match(await page.locator('.report-toolbar').innerText(), /固定演示日/);
  assert.match(await page.locator('.refund-note').innerText(), /未纳入本版口径/);
}

async function evidence(page, label) {
  await page.locator('.metric-card').filter({ has: page.locator('.metric-top').getByText('支付销售额', { exact: true }) }).click();
  const drawer = page.getByRole('dialog', { name: '支付销售额 · 来源与口径' });
  await drawer.locator('.data-table tbody tr').first().waitFor();
  const rows = {};
  for (const tab of ['支付订单', '核销记录', '售后记录']) {
    await drawer.getByRole('button', { name: new RegExp(`^${tab}`) }).click();
    rows[tab] = await drawer.locator('.data-table tbody tr').count();
    assert.ok(rows[tab] > 0, `${tab} evidence must contain source records`);
  }
  await capture(page, `${label}-evidence`);
  await drawer.getByRole('button', { name: '关闭抽屉' }).click();
  return rows;
}

async function main() {
  assert.ok(credentials.login && credentials.password, 'Set ZZG_TEST_LOGIN and ZZG_TEST_PASSWORD before running; credentials are never written to artifacts.');
  await fs.mkdir(OUTPUT, { recursive: true });
  const { chromium } = require(PLAYWRIGHT);
  browser = await chromium.launch({ executablePath: EDGE, headless: true });
  const desktop = await newPage({ width: 1366, height: 900 });
  const session = await step('desktop login', () => login(desktop, 'desktop'), false);
  await step('prepare normal demo source through UI', async () => {
    await navigate(desktop, '商家连接');
    return runTask(desktop, '/connection/demo', () => desktop.getByRole('button', { name: /^(重新演示正常经营店|使用正常经营演示店)$/ }).click());
  });
  await step('desktop normal-day report 316 / 6 / 214', async () => {
    await navigate(desktop, '经营首页');
    await checkMetrics(desktop);
    await capture(desktop, 'desktop-overview');
  });
  await step('desktop report evidence', () => evidence(desktop, 'desktop'));
  await step('desktop synchronize report through task monitor', () => runTask(desktop, '/reports/sync', () => desktop.getByRole('button', { name: '同步并生成日报' }).click()));
  await step('desktop package measurement and draft', async () => {
    await navigate(desktop, '套餐草稿');
    await desktop.locator('.product-card').first().waitFor();
    await capture(desktop, 'desktop-products');
    const card = desktop.locator('.product-card').filter({ hasText: '¥38.00' });
    assert.equal(await card.count(), 1, 'Expected one ¥38 reference-price product');
    const productResponse = await desktop.request.get(`${ORIGIN}/api/v1/products`);
    assert.equal(productResponse.status(), 200);
    const products = await productResponse.json();
    const product = products.find(item => item.package_input?.reference_price_fen === 3800);
    assert.ok(product?.id, '¥38 product must have a string ID');
    const result = await runTask(desktop, `/products/${encodeURIComponent(product.id)}/propose`, () => card.getByRole('button', { name: '运行测算' }).click());
    await card.locator('.open-draft').click();
    const drawer = desktop.getByRole('dialog', { name: '审核套餐草稿' });
    assert.equal(await drawer.locator('#draft-price').inputValue(), '40.00');
    await capture(desktop, 'desktop-draft');
    return result;
  });
  await step('draft ¥39 blocks confirmation; ¥40 confirms and exports', async () => {
    const drawer = desktop.getByRole('dialog', { name: '审核套餐草稿' });
    await drawer.locator('#draft-price').fill('39.00');
    await drawer.getByRole('button', { name: '保存并重新校验' }).click();
    await drawer.locator('.validation-errors').waitFor();
    assert.equal(await drawer.locator('#draft-price').inputValue(), '39.00');
    assert.equal(await drawer.getByRole('button', { name: '确认当前版本', exact: true }).isDisabled(), true);
    await capture(desktop, 'desktop-draft-rejected39');
    await drawer.locator('#draft-price').fill('40.00');
    await drawer.getByRole('button', { name: '保存并重新校验' }).click();
    await drawer.getByText('当前版本已保存并通过内部校验。', { exact: true }).waitFor();
    assert.equal(await drawer.locator('.validation-errors').count(), 0);
    await drawer.getByRole('button', { name: '确认当前版本', exact: true }).click();
    await drawer.getByRole('button', { name: '当前版本已确认', exact: true }).waitFor();
    await drawer.getByRole('button', { name: '导出已确认草稿' }).click();
    const link = drawer.getByRole('link', { name: '下载已生成的 Markdown 文件' });
    await link.waitFor();
    const downloadPromise = desktop.waitForEvent('download');
    await link.click();
    const download = await downloadPromise;
    const filename = 'confirmed-draft.md';
    await download.saveAs(path.join(OUTPUT, filename));
    const content = await fs.readFile(path.join(OUTPUT, filename), 'utf8');
    assert.match(content, /40(?:\.00)?/);
    assert.match(content, /MOCK|模拟|演示/i);
    assert.match(content, /版本|version/i);
    assert.match(content, /尚未发布/);
    await capture(desktop, 'desktop-draft-confirmed');
    await drawer.getByRole('button', { name: '关闭抽屉' }).click();
    return { export: filename, bytes: Buffer.byteLength(content, 'utf8') };
  });
  await step('merchant registration keeps leading zeroes and Live stays blocked', async () => {
    await navigate(desktop, '商家连接');
    await desktop.locator('#store-alias').fill('验收演示门店');
    await desktop.locator('#account-id').fill('0000123456789');
    await desktop.getByRole('button', { name: '保存商家登记' }).click();
    await desktop.getByText('商家账号已登记。登记完成后，仍需官方授权与连接检查。', { exact: true }).waitFor();
    assert.equal(await desktop.locator('#account-id').inputValue(), '0000123456789');
    const check = await runTask(desktop, '/connection/check', () => desktop.getByRole('button', { name: '检查连接', exact: true }).click(), 'blocked');
    assert.equal(await desktop.getByRole('button', { name: '切换为真实数据' }).isDisabled(), true);
    const connectionResponse = await desktop.request.get(`${ORIGIN}/api/v1/connection`);
    assert.equal(connectionResponse.status(), 200);
    const connection = await connectionResponse.json();
    assert.equal(connection.registered_account_id, '0000123456789');
    assert.equal(connection.active_source.mode, 'MOCK');
    assert.equal(connection.live_ready, false);
    const blocked = await desktop.request.post(`${ORIGIN}/api/v1/connection/mode`, {
      headers: { Origin: ORIGIN, 'X-CSRF-Token': session.csrf_token, 'Idempotency-Key': randomUUID() },
      data: { target_mode: 'LIVE', expected_mode_version: connection.mode_version },
    });
    assert.equal(blocked.status(), 409, `Live switch must be rejected, received ${blocked.status()}`);
    await capture(desktop, 'desktop-connection');
    return { check, live_block_status: blocked.status(), blockers: connection.live_blockers.length };
  });
  const mobile = await newPage({ width: 390, height: 844 });
  await step('mobile login', () => login(mobile, 'mobile'), false);
  await step('mobile normal-day report and layout', async () => {
    await checkMetrics(mobile);
    await capture(mobile, 'mobile-overview');
  });
  await step('mobile evidence and layout', () => evidence(mobile, 'mobile'));
  await step('mobile products and draft layout', async () => {
    await navigate(mobile, '套餐草稿');
    await mobile.locator('.product-card').first().waitFor();
    await capture(mobile, 'mobile-products');
    await mobile.locator('.product-card').filter({ hasText: '¥38.00' }).locator('.open-draft').click();
    await mobile.getByRole('dialog', { name: '审核套餐草稿' }).waitFor();
    await capture(mobile, 'mobile-draft');
    await mobile.getByRole('button', { name: '关闭抽屉' }).click();
  });
  await step('mobile merchant connection and Live gate layout', async () => {
    await navigate(mobile, '商家连接');
    assert.equal(await mobile.getByRole('button', { name: '切换为真实数据' }).isDisabled(), true);
    await capture(mobile, 'mobile-connection');
  });
  await step('browser console and network clean', async () => {
    // Edge emits a console resource message for the intentionally unauthenticated bootstrap.
    report.expected_http_errors = expectedHttpErrors;
    report.console_errors = report.console_errors.filter(item => !/Failed to load resource: the server responded with a status of 401/.test(item.text));
    assert.deepEqual(report.console_errors, [], 'Unexpected browser console errors');
    assert.deepEqual(report.page_errors, [], 'Uncaught page errors');
    assert.deepEqual(report.request_failures, [], 'Failed browser requests');
    assert.deepEqual(report.http_errors, [], 'Unexpected HTTP errors');
    return { checked_pages: report.layouts.length, expected_unauthenticated_requests: expectedHttpErrors.length };
  });
  report.result = 'passed';
}

main().catch(async error => {
  report.result = 'failed';
  report.failure = error.message;
  process.stderr.write(`FAIL ${error.message}\n`);
  if (browser) {
    const pages = contexts.flatMap(context => context.pages());
    for (let i = 0; i < pages.length; i++) {
      try { await pages[i].screenshot({ path: path.join(OUTPUT, `failure-${i + 1}.png`), fullPage: true }); } catch {}
    }
  }
  process.exitCode = 1;
}).finally(async () => {
  report.finished_at = new Date().toISOString();
  await fs.mkdir(OUTPUT, { recursive: true });
  await fs.writeFile(path.join(OUTPUT, 'browser-smoke-report.json'), JSON.stringify(report, null, 2) + '\n', 'utf8');
  if (browser) await browser.close();
  process.stdout.write(`Report: ${path.join(OUTPUT, 'browser-smoke-report.json')}\n`);
});
