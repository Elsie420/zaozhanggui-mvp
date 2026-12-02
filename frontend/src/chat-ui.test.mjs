import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';

const require = createRequire(import.meta.url);
for (const extension of ['.ts', '.tsx']) {
  require.extensions[extension] = (module, filename) => {
    const { outputText } = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } });
    module._compile(outputText, filename);
  };
}
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { shouldSendChat, safeExportUrl } = require('./chat.ts');
const no = () => {};

test('中文输入法和 Shift+Enter 不触发发送，下载链接只接受本应用导出', () => {
  assert.equal(shouldSendChat({ key: 'Enter', shiftKey: false, isComposing: true }), false);
  assert.equal(shouldSendChat({ key: 'Enter', shiftKey: false, isComposing: false, keyCode: 229 }), false);
  assert.equal(shouldSendChat({ key: 'Enter', shiftKey: true, isComposing: false }), false);
  assert.equal(shouldSendChat({ key: 'Enter', shiftKey: false, isComposing: false }), true);
  assert.equal(safeExportUrl('javascript:alert(1)'), null);
  assert.equal(safeExportUrl('https://outside.example/api/v1/exports/a/download'), null);
  assert.equal(safeExportUrl('/api/v1/exports/a1-b2/download'), '/api/v1/exports/a1-b2/download');
});

test('历史消息使用发送时的范围，文本转义，运行中不宣称业务完成', () => {
  assert.ok(fs.existsSync(new URL('./components/ChatMessages.tsx', import.meta.url)), '需要聊天业务卡片组件');
  const { ChatMessageView } = require('./components/ChatMessages.tsx');
  const html = renderToStaticMarkup(React.createElement(ChatMessageView, {
    message: { id: 'm1', role: 'assistant', text: '<img src=x onerror=alert(1)>', status: 'running', execution_mode: 'RULES', platform: 'MEITUAN_CATERING', mode: 'MOCK', cards: [], created_at: '2026-11-17T01:00:00Z' },
    busy: false, onConfirm: no, onChoose: no, onDraft: no, onReport: no,
  }));
  assert.match(html, /美团餐饮到店/);
  assert.match(html, /模拟数据/);
  assert.match(html, /正在处理/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img|已同步|业务已完成/);
});

test('确认卡只展示明确按钮，过期动作禁用，草稿版本与金额可核对', () => {
  assert.ok(fs.existsSync(new URL('./components/ChatMessages.tsx', import.meta.url)), '需要聊天业务卡片组件');
  const { ChatMessageView } = require('./components/ChatMessages.tsx');
  const message = { id: 'm2', role: 'assistant', text: '请核对', status: 'succeeded', platform: 'DOUYIN_LIFE', mode: 'MOCK', cards: [
    { type: 'action', title: '保存草稿修改', data: { action_id: 'a2', summary: '38 元改为 40 元', expires_at: '2020-01-01T00:00:00Z' } },
    { type: 'draft', title: '双人餐', data: { id: 'd1', version: 2, content: { title: '双人餐', price_fen: 4000 }, validation: { valid: true }, calculation: {} } },
  ], created_at: '2026-11-17T01:00:00Z' };
  const html = renderToStaticMarkup(React.createElement(ChatMessageView, { message, busy: false, onConfirm: no, onChoose: no, onDraft: no, onReport: no }));
  assert.match(html, /已过期/);
  assert.match(html, /disabled/);
  assert.match(html, /v2/);
  assert.match(html, /40\.00/);
  assert.doesNotMatch(html, /<pre|action_id|a2/);
});

test('模型配置分开显示工具和思考能力，未知能力不能启用，不回显旧凭据', () => {
  assert.ok(fs.existsSync(new URL('./pages/ModelConfigPanel.tsx', import.meta.url)), '需要管理员模型配置');
  const { ModelConfigForm } = require('./pages/ModelConfigPanel.tsx');
  const html = renderToStaticMarkup(React.createElement(ModelConfigForm, {
    config: { version: 2, base_url: 'https://api.example.com/v1', model: 'unknown', enabled: false, has_api_key: true, thinking_mode: 'non_reasoning', capabilities: { connection: true, tools: true, thinking_off: false, verified: false }, api_key: 'must-not-read-back' },
    busy: false, error: '', onSave: no, onTest: no,
  }));
  assert.match(html, /工具调用/);
  assert.match(html, /关闭思考/);
  assert.match(html, /已配置/);
  assert.match(html, /type="password"/);
  assert.match(html, /10 秒/);
  assert.doesNotMatch(html, /must-not-read-back/);
  assert.match(html, /disabled=""[^>]*>启用模型/);
});
