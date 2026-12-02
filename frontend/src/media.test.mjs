import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./api.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const client = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('媒体上传携带 CSRF，保留浏览器生成 multipart boundary', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response('{"id":"asset-1"}'); };
  try {
    client.setCsrfToken('csrf-from-session');
    await client.api.mediaUpload(new File(['image'], '菜品.png', { type: 'image/png' }));
    assert.equal(calls[0].url, '/api/v1/media/assets');
    assert.equal(calls[0].options.headers['X-CSRF-Token'], 'csrf-from-session');
    assert.equal(calls[0].options.headers['Content-Type'], undefined);
    assert.equal(calls[0].options.credentials, 'same-origin');
    assert.ok(calls[0].options.body instanceof FormData);
    assert.equal(calls[0].options.body.get('file').name, '菜品.png');
  } finally { globalThis.fetch = previous; }
});

test('创建作品断网后可使用相同幂等键恢复提交', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  const payload = { kind: 'image', title: '招牌菜', selling_points: '现炒', price_text: '39元', assets: [], allow_ai: true };
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    if (calls.length === 1) throw new TypeError('network lost');
    return new Response('{"id":"work-1","status":"queued"}');
  };
  try {
    await assert.rejects(client.api.mediaCreate(payload, 'stable-operation-key'), error => error.code === 'NETWORK_ERROR');
    const work = await client.api.mediaCreate(payload, 'stable-operation-key');
    assert.equal(work.id, 'work-1');
    assert.equal(calls[0].options.headers['Idempotency-Key'], 'stable-operation-key');
    assert.equal(calls[1].options.headers['Idempotency-Key'], 'stable-operation-key');
    assert.deepEqual(JSON.parse(calls[1].options.body), payload);
  } finally { globalThis.fetch = previous; }
});

test('媒体轮询可取消，修改文案与恢复步骤使用独立接口', async () => {
  const previous = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response('{}'); };
  try {
    const abort = new AbortController();
    await client.api.mediaWork('work/1', abort.signal);
    await client.api.mediaRender('work/1', { title: '新菜名', selling_points: '实惠', price_text: '' }, 'render-operation');
    await client.api.mediaRetry('work/1', 'retry-operation');
    assert.equal(calls[0].options.signal, abort.signal);
    assert.equal(calls[0].url, '/api/v1/media/works/work%2F1');
    assert.equal(calls[1].url, '/api/v1/media/works/work%2F1/render');
    assert.equal(calls[1].options.headers['Idempotency-Key'], 'render-operation');
    assert.equal(calls[2].url, '/api/v1/media/works/work%2F1/retry');
    assert.equal(calls[2].options.headers['Idempotency-Key'], 'retry-operation');
  } finally { globalThis.fetch = previous; }
});
