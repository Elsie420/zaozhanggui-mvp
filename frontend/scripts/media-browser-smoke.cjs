/* UI-only acceptance with intercepted synthetic API responses; never calls a model.
 * Build the frontend and run Vite preview on 127.0.0.1:4174 first.
 * Uses the bundled Playwright runtime and installed Edge, like browser-smoke.cjs.
 */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('C:/Users/L/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const ORIGIN = process.env.ZZG_MEDIA_UI_ORIGIN || 'http://127.0.0.1:4174';
const OUTPUT = path.resolve(__dirname, '../../docs/qa/media');
const imageBytes = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64');
const asset = { id: 'asset-synthetic', kind: 'image', filename: '实拍样例.png', url: '/api/v1/media/assets/asset-synthetic/download' };
const session = { role: 'OWNER', user: { display_name: '验收掌柜' }, store: { id: 'media-ui-test', name: '小灶验收店' }, csrf_token: 'ui-only-csrf', demo_only: true };
const report = { scope: 'synthetic UI only; no provider requests', steps: [], screenshots: [], layouts: [], page_errors: [], result: 'running' };
let browser;
let works = [];
let configured = true;
let enabled = true;
let breakCreateOnce = true;
let holdNextCreate = false;
let heldCreateRoute;
let rejectRecoveryOnce = false;
let holdNextList = false;
let heldListRoute;
let heldListSnapshot;
const creates = [];
const renders = [];
async function step(name, action) { await action(); report.steps.push(name); process.stdout.write(`PASS ${name}\n`); }
function work(body, id) { return { ...body, id, status: 'succeeded', progress: '制作完成', error: null, created_at: '2026-11-17T04:00:00Z', assets: [asset], output_url: asset.url, cover_url: asset.url }; }
async function mock(context) {
  await context.route('**/api/v1/**', async route => {
    const req = route.request();
    const url = new URL(req.url());
    const endpoint = url.pathname.replace('/api/v1', '');
    const json = value => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(value) });
    if (endpoint === '/auth/me') return json(session);
    if (endpoint === '/reports/latest') return json(null);
    // Prove an unavailable business endpoint does not block the media page.
    if (endpoint === '/connections') return route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ detail: '经营数据测试故障' }) });
    if (['/products', '/notifications', '/reports'].includes(endpoint)) return json([]);
    if (endpoint === '/drafts') return json([{ id: 'draft-ui', status: 'CONFIRMED', content: { title: '招牌双人餐', description: '现炒好滋味', price_fen: 5990 } }]);
    if (endpoint === '/media/status') return json({ enabled, configured, image_ready: enabled && configured, video_ready: enabled, message: enabled ? '创作服务已就绪' : '内容创作尚未启用' });
    if (endpoint === '/media/assets' && req.method() === 'POST') {
      assert.equal(req.headers()['x-csrf-token'], session.csrf_token);
      assert.match(req.headers()['content-type'], /multipart\/form-data; boundary=/);
      return json(asset);
    }
    if (/^\/media\/assets\/[^/]+\/download$/.test(endpoint)) return route.fulfill({ status: 200, contentType: 'image/png', body: imageBytes });
    if (endpoint === '/media/works' && req.method() === 'GET') {
      if (holdNextList) { holdNextList = false; heldListRoute = route; heldListSnapshot = JSON.stringify(works); return; }
      return json(works);
    }
    if (endpoint === '/media/works' && req.method() === 'POST') {
      creates.push({ key: req.headers()['idempotency-key'], body: req.postDataJSON() });
      assert.equal(req.headers()['x-csrf-token'], session.csrf_token);
      if (rejectRecoveryOnce) { rejectRecoveryOnce = false; return route.fulfill({ status: 403, contentType: 'application/json', body: JSON.stringify({ detail: '会话已失效，请重新登录' }) }); }
      if (holdNextCreate) { holdNextCreate = false; heldCreateRoute = route; return; }
      if (breakCreateOnce) { breakCreateOnce = false; return route.abort('connectionreset'); }
      const result = work(req.postDataJSON(), `work-${creates.length}`);
      works = [result, ...works];
      return json(result);
    }
    if (/^\/media\/works\/[^/]+\/render$/.test(endpoint)) {
      renders.push(req.postDataJSON());
      const result = work({ ...works[0], ...req.postDataJSON() }, 'work-rerender');
      works = [result, ...works];
      return json(result);
    }
    throw new Error(`Unexpected synthetic API request: ${req.method()} ${endpoint}`);
  });
}
async function navigate(page) { await page.locator(page.viewportSize().width < 800 ? '.mobile-nav' : '.desktop-nav').getByRole('button', { name: /^内容创作/ }).click(); await page.getByRole('heading', { name: '内容创作.' }).waitFor(); }
async function capture(page, name) {
  await page.screenshot({ path: path.join(OUTPUT, `${name}.png`), fullPage: true, animations: 'disabled' });
  const layout = await page.evaluate(() => ({ viewport: innerWidth, width: document.documentElement.scrollWidth, background: getComputedStyle(document.querySelector('.media-form-card')).backgroundColor }));
  assert.ok(layout.width <= layout.viewport + 1, `${name}: horizontal overflow ${JSON.stringify(layout)}`);
  assert.equal(layout.background, 'rgb(255, 254, 250)');
  report.screenshots.push(`${name}.png`); report.layouts.push({ name, ...layout });
}
async function main() {
  await fs.mkdir(OUTPUT, { recursive: true });
  browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true });
  const context = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: 'zh-CN', reducedMotion: 'reduce' });
  await mock(context);
  const page = await context.newPage();
  page.on('pageerror', error => report.page_errors.push(error.message));
  await page.goto(ORIGIN);
  await step('business data failure leaves content creation usable', async () => {
    await navigate(page);
    await page.getByLabel('宣传主题必填').waitFor();
    assert.equal(await page.getByText('经营数据测试故障', { exact: true }).count(), 0);
    assert.equal(await page.locator('.scope-toolbar').count(), 0);
    await page.getByLabel('从已确认套餐带入').selectOption('draft-ui');
    assert.equal(await page.getByLabel('宣传主题必填').inputValue(), '招牌双人餐');
    await capture(page, 'desktop-image');
  });
  await step('ambiguous submit survives reload and reuses exact key and body', async () => {
    await page.getByRole('button', { name: '生成宣传图', exact: true }).click();
    await page.getByRole('button', { name: '继续查询本次提交' }).waitFor();
    assert.equal(creates.length, 1);
    await page.reload(); await navigate(page);
    await page.getByRole('button', { name: '继续查询本次提交' }).click();
    await page.getByRole('link', { name: '下载作品', exact: true }).waitFor();
    assert.equal(creates.length, 2);
    assert.deepEqual(creates[0], creates[1]);
    assert.equal(await page.locator('.media-recovery').count(), 0);
  });
  await step('copy editing requests local rerender without creating another work', async () => {
    await page.getByRole('button', { name: '修改文案', exact: true }).click();
    const drawer = page.getByRole('dialog', { name: '修改作品文案' });
    await drawer.getByLabel('价格文案').fill('双人餐 69.9 元');
    await drawer.getByRole('button', { name: '保存并重新制作' }).click();
    await drawer.waitFor({ state: 'hidden' });
    assert.equal(creates.length, 2); assert.equal(renders.length, 1); assert.equal(renders[0].price_text, '双人餐 69.9 元');
  });
  await step('late response from an unmounted page preserves a newer pending operation', async () => {
    holdNextCreate = true;
    await page.getByLabel('宣传主题必填').fill('第一次制作');
    await page.getByRole('button', { name: '生成宣传图', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.media-recovery'));
    await page.locator('.desktop-nav').getByRole('button', { name: /^经营首页/ }).click();
    await navigate(page);
    await page.getByRole('button', { name: '继续查询本次提交' }).click();
    await page.locator('.media-recovery').waitFor({ state: 'hidden' });
    breakCreateOnce = true;
    await page.getByLabel('宣传主题必填').fill('第二次制作');
    await page.getByRole('button', { name: '生成宣传图', exact: true }).click();
    await page.getByRole('button', { name: '继续查询本次提交' }).waitFor();
    const pendingBefore = await page.evaluate(() => sessionStorage.getItem('zaozhanggui-media-pending:media-ui-test'));
    assert.equal(JSON.parse(pendingBefore).body.title, '第二次制作');
    await heldCreateRoute.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(works[0]) });
    await page.waitForTimeout(150);
    const pendingAfter = await page.evaluate(() => sessionStorage.getItem('zaozhanggui-media-pending:media-ui-test'));
    assert.equal(pendingAfter, pendingBefore, 'Old page response must not erase a newer operation key');
    await page.getByRole('button', { name: '继续查询本次提交' }).click();
    await page.locator('.media-recovery').waitFor({ state: 'hidden' });
  });
  await step('authorization failure retains exact pending operation for recovery', async () => {
    breakCreateOnce = true;
    await page.getByLabel('宣传主题必填').fill('会话恢复制作');
    await page.getByRole('button', { name: '生成宣传图', exact: true }).click();
    await page.getByRole('button', { name: '继续查询本次提交' }).waitFor();
    const before = await page.evaluate(() => sessionStorage.getItem('zaozhanggui-media-pending:media-ui-test'));
    rejectRecoveryOnce = true;
    await page.getByRole('button', { name: '继续查询本次提交' }).click();
    await page.locator('.error-box').filter({ hasText: '会话已失效，请重新登录' }).waitFor();
    assert.equal(await page.evaluate(() => sessionStorage.getItem('zaozhanggui-media-pending:media-ui-test')), before);
    await page.getByRole('button', { name: '继续查询本次提交' }).click();
    await page.locator('.media-recovery').waitFor({ state: 'hidden' });
    assert.deepEqual(creates.at(-3), creates.at(-1));
  });
  await step('stale list response cannot erase a newly accepted work', async () => {
    holdNextList = true;
    await page.getByRole('button', { name: '刷新作品', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('.media-history .text-button').disabled);
    await page.getByLabel('宣传主题必填').fill('刷新期间的新作品');
    await page.getByRole('button', { name: '生成宣传图', exact: true }).click();
    await page.locator('.media-work').filter({ hasText: '刷新期间的新作品' }).waitFor();
    await heldListRoute.fulfill({ status: 200, contentType: 'application/json', body: heldListSnapshot });
    await page.waitForTimeout(150);
    assert.equal(await page.locator('.media-work').filter({ hasText: '刷新期间的新作品' }).count(), 1);
  });
  await step('upload, tagging and real-only video remain usable without provider key', async () => {
    await page.getByRole('tab', { name: '自动成片' }).click();
    await page.getByLabel('宣传主题必填').fill('小店今日好味');
    await page.locator('input[type=file]').setInputFiles({ name: '实拍样例.png', mimeType: 'image/png', buffer: imageBytes });
    await page.getByLabel('实拍样例.png的素材类型').selectOption('store');
    const before = creates.length;
    await page.getByRole('button', { name: '开始自动成片', exact: true }).click();
    await page.locator('.error-box').filter({ hasText: '补一个 AI 镜头需要先有两类实拍素材。' }).waitFor();
    assert.equal(creates.length, before, 'Missing real categories must be explained before submission');
    configured = false;
    await page.getByRole('button', { name: '刷新作品', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('input[type=checkbox]').disabled);
    assert.equal(await page.getByRole('checkbox').isDisabled(), true);
    await capture(page, 'desktop-video');
    await page.getByRole('button', { name: '开始自动成片', exact: true }).click();
    await page.getByRole('button', { name: '开始自动成片', exact: true }).waitFor({ state: 'visible' });
    await page.waitForFunction(() => !document.querySelector('.media-submit').disabled);
    assert.equal(creates.at(-1).body.allow_ai, false); assert.equal(creates.at(-1).body.assets[0].tag, 'store');
  });
  await step('unknown submission is visible without automatic retry', async () => {
    works.unshift({ ...work({ kind: 'image', title: '已拒绝的生成', selling_points: '', price_text: '' }, 'work-rejected'), status: 'failed', can_retry: false, output_url: null, cover_url: null, error: '原提交无法安全重发，请核对供应商记录' });
    await page.getByRole('button', { name: '刷新作品', exact: true }).click();
    await page.locator('.media-work').filter({ hasText: '已拒绝的生成' }).click();
    assert.equal(await page.getByRole('button', { name: '继续制作', exact: true }).count(), 0);
    works.unshift({ ...work({ kind: 'image', title: '需核对的生成', selling_points: '', price_text: '' }, 'work-unknown'), status: 'unknown', output_url: null, cover_url: null, error: '供应商受理结果待核对' });
    await page.getByRole('button', { name: '刷新作品', exact: true }).click();
    await page.locator('.media-work').filter({ hasText: '需核对的生成' }).click();
    await page.getByText('生成是否受理需要管理员核对，暂不重复生成。').waitFor();
    assert.equal(await page.getByRole('button', { name: '继续制作', exact: true }).count(), 0);
    assert.equal(creates.length, 11);
  });
  await step('mobile cream and green layout and disabled service history', async () => {
    enabled = false;
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: '刷新作品', exact: true }).click();
    await page.getByRole('heading', { name: '内容创作.' }).waitFor();
    await page.getByRole('tab', { name: '一键生图' }).click();
    assert.equal(await page.getByRole('button', { name: '生成宣传图', exact: true }).isDisabled(), true);
    assert.ok(await page.locator('.media-work').count() > 0);
    await capture(page, 'mobile-image');
    await page.getByRole('tab', { name: '自动成片' }).click();
    await capture(page, 'mobile-video');
  });
  assert.deepEqual(report.page_errors, []);
  report.result = 'passed';
}
main().catch(error => { report.result = 'failed'; report.failure = error.stack; process.stderr.write(`${error.stack}\n`); process.exitCode = 1; }).finally(async () => {
  await fs.mkdir(OUTPUT, { recursive: true });
  await fs.writeFile(path.join(OUTPUT, 'media-ui-report.json'), `${JSON.stringify(report, null, 2)}\n`);
  if (browser) await browser.close();
});
