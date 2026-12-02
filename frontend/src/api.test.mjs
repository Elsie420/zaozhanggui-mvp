import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./api.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const client = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('iframe 会话通过魔搭兼容头恢复，退出清理令牌，存储被禁用时仍可使用内存会话', async () => {
  const previousFetch = globalThis.fetch;
  const previousStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const stored = new Map();
  const calls = [];
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: { getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value), removeItem: key => stored.delete(key) } });
  globalThis.fetch = async (_url, options) => { calls.push(options); return new Response('{}', { status: 200 }); };
  try {
    client.setAuthToken('iframe-session');
    assert.equal(stored.get('zzg.session.token'), 'iframe-session');
    const restored = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}#restored`);
    await restored.api.me();
    assert.equal(calls[0].headers['X-Zzg-Ctx'], 'iframe-session');
    assert.equal(calls[0].headers.Authorization, undefined);
    client.setAuthToken('');
    await client.api.me();
    assert.equal(stored.has('zzg.session.token'), false);
    assert.equal(calls[1].headers['X-Zzg-Ctx'], undefined);
    Object.defineProperty(globalThis, 'localStorage', { configurable: true, get() { throw new DOMException('Blocked', 'SecurityError'); } });
    const blocked = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}#blocked`);
    blocked.setAuthToken('memory-session');
    await blocked.api.me();
    assert.equal(calls[2].headers['X-Zzg-Ctx'], 'memory-session');
    blocked.setAuthToken('');
    await blocked.api.me();
    assert.equal(calls[3].headers['X-Zzg-Ctx'], undefined);
  } finally {
    client.setAuthToken('');
    globalThis.fetch = previousFetch;
    if (previousStorage) Object.defineProperty(globalThis, 'localStorage', previousStorage);
    else delete globalThis.localStorage;
  }
});

test('平台和模式筛选隔离请求，旧调用保留原 URL', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url) => { calls.push(url); return new Response('{}', { status: 200 }); };
  try {
    await client.api.report();
    await client.api.report('ALL', 'MOCK');
    await client.api.products('MEITUAN_CATERING', 'LIVE');
    await client.api.drafts('ALL', 'MOCK');
    await client.api.connections();
    await client.api.demo('normal', 2, 'TAOBAO_SHANGOU_INSTORE');
    await client.api.sync('MEITUAN_CATERING');
    assert.deepEqual(calls, ['/api/v1/reports/latest', '/api/v1/reports/latest?platform=ALL&mode=MOCK', '/api/v1/products?platform=MEITUAN_CATERING&mode=LIVE', '/api/v1/drafts?platform=ALL&mode=MOCK', '/api/v1/connections', '/api/v1/connection/demo?platform=TAOBAO_SHANGOU_INSTORE', '/api/v1/reports/sync?platform=MEITUAN_CATERING']);
  } finally { globalThis.fetch = previous; }
});

test('同源写入携带服务端 CSRF、JSON 与独立幂等键，并保留字符串平台 ID', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response(JSON.stringify({ id: 'connection' }), { status: 200 }); };
  try {
    client.setCsrfToken('server-token');
    await client.api.register('本店', '000123456789012345678');
    await client.api.register('本店', '000123456789012345678');
    assert.equal(calls[0].options.credentials, 'same-origin');
    assert.equal(calls[0].options.headers['X-CSRF-Token'], 'server-token');
    assert.equal(calls[0].options.headers['Content-Type'], 'application/json');
    assert.match(calls[0].options.headers['Idempotency-Key'], /^[a-f0-9-]{36}$/);
    assert.notEqual(calls[0].options.headers['Idempotency-Key'], calls[1].options.headers['Idempotency-Key']);
    assert.equal(JSON.parse(calls[0].options.body).account_id, '000123456789012345678');
  } finally { globalThis.fetch = previous; }
});

test('草稿版本冲突和校验错误保持失败，不返回伪造成功数据', async () => {
  const previous = globalThis.fetch;
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: { code: 'DRAFT_VERSION_CONFLICT', message: '草稿已更新，请读取最新版本' } }), { status: 409 });
  try {
    await assert.rejects(client.api.saveDraft('draft/1', 3, '套餐', '菜品', 3900), error => error instanceof client.ApiError && error.status === 409 && error.code === 'DRAFT_VERSION_CONFLICT' && error.message.includes('读取最新版本'));
  } finally { globalThis.fetch = previous; }
});

test('确认发送当前版本和内容哈希；导出使用有审计的 POST', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response('{}', { status: 200 }); };
  try {
    const draft = { id: 'draft-1', version: 7, content_hash: 'latest-hash' };
    await client.api.confirm(draft);
    await client.api.export(draft);
    assert.deepEqual(JSON.parse(calls[0].options.body), { expected_version: 7, content_hash: 'latest-hash' });
    assert.equal(calls[1].options.method, 'POST');
    assert.deepEqual(JSON.parse(calls[1].options.body), { expected_version: 7 });
  } finally { globalThis.fetch = previous; }
});

test('管理员运行状态只读请求使用同源 GET', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  const expected = { status: 'ok', database: true, migration: true, worker: true, demo_only: true };
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    return new Response(JSON.stringify(expected), { status: 200 });
  };
  try {
    assert.deepEqual(await client.api.adminStatus(), expected);
    assert.equal(calls[0].url, '/api/v1/admin/status');
    assert.equal(calls[0].options.method, 'GET');
    assert.equal(calls[0].options.credentials, 'same-origin');
    assert.equal(calls[0].options.headers['X-CSRF-Token'], undefined);
    assert.equal(calls[0].options.headers['Idempotency-Key'], undefined);
  } finally { globalThis.fetch = previous; }
});
