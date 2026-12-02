import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./api.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const { api, setCsrfToken } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('对话断网重试保留消息幂等键和原平台快照', async () => {
  assert.equal(typeof api.chatSend, 'function', '需要持久对话发送接口');
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    if (calls.length === 1) throw new TypeError('network lost');
    return new Response('{"status":"queued"}', { status: 202 });
  };
  const body = { text: '同步经营数据', platform: 'MEITUAN_CATERING', mode: 'MOCK' };
  try {
    setCsrfToken('session-csrf');
    await assert.rejects(api.chatSend('conversation/1', body, 'message-retry-key'));
    await api.chatSend('conversation/1', body, 'message-retry-key');
    assert.equal(calls[0].url, '/api/v1/chat/conversations/conversation%2F1/messages');
    assert.deepEqual(JSON.parse(calls[1].options.body), body);
    assert.equal(calls[0].options.headers['Idempotency-Key'], calls[1].options.headers['Idempotency-Key']);
    assert.equal(calls[1].options.headers['X-CSRF-Token'], 'session-csrf');
  } finally { globalThis.fetch = original; }
});

test('具体操作卡确认与模型配置测试分别使用有 CSRF 的 POST', async () => {
  assert.equal(typeof api.chatConfirm, 'function', '需要显式操作卡确认接口');
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response('{}'); };
  try {
    setCsrfToken('csrf-action');
    await api.chatConfirm('action/2', 'action-retry-key');
    await api.modelConfigTest(3);
    assert.equal(calls[0].url, '/api/v1/chat/actions/action%2F2/confirm');
    assert.equal(calls[0].options.headers['Idempotency-Key'], 'action-retry-key');
    assert.equal(calls[1].url, '/api/v1/admin/model-config/test');
    assert.equal(calls[1].options.method, 'POST');
    assert.equal(calls[1].options.headers['X-CSRF-Token'], 'csrf-action');
    assert.deepEqual(JSON.parse(calls[1].options.body), { version: 3 });
  } finally { globalThis.fetch = original; }
});
