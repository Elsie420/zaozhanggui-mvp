import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';
const source = await fs.readFile(new URL('./platform.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const helpers = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
test('同步全部仅选择当前模式的活动平台，绝不混入真实数据', () => {
  const connections = [{ platform: 'DOUYIN_LIFE', active_source: { mode: 'MOCK' } }, { platform: 'MEITUAN_CATERING', active_source: { mode: 'LIVE' } }, { platform: 'TAOBAO_SHANGOU_INSTORE', active_source: null }];
  assert.deepEqual(helpers.syncTargets(connections, 'ALL', 'MOCK'), ['DOUYIN_LIFE']);
  assert.deepEqual(helpers.syncTargets(connections, 'MEITUAN_CATERING', 'MOCK'), []);
});
test('其他平台成本草稿保持不支持，融合证据使用真实单平台日报', () => {
  assert.equal(helpers.supportsCost({ platform: 'MEITUAN_CATERING', support_status: 'SUPPORTED' }), false);
  assert.equal(helpers.supportsCost({ platform: 'DOUYIN_LIFE', support_status: 'SUPPORTED' }), true);
  assert.deepEqual(helpers.evidenceReports({ id: 'fusion:MOCK:day', platform: 'ALL', platform_breakdown: [{ id: 'real-report', platform: 'DOUYIN_LIFE' }] }).map(value => value.id), ['real-report']);
});
