import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';

const require = createRequire(import.meta.url);
for (const extension of ['.ts', '.tsx']) {
  require.extensions[extension] = (module, filename) => {
    const { outputText } = ts.transpileModule(fs.readFileSync(filename, 'utf8'), { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } });
    module._compile(outputText, filename);
  };
}
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { EvidenceDrawer, EvidenceRecords } = require('./EvidenceDrawer.tsx');

test('融合证据按对象格式显示部分覆盖和排除平台，保留原因且不输出对象字符串', () => {
  const metric = { value: 8, quality: 'PARTIAL', covered_platforms: ['DOUYIN_LIFE', 'MEITUAN_CATERING'], partial_platforms: [{ platform: 'MEITUAN_CATERING', reason: '撤销覆盖未验收' }], excluded_platforms: [{ platform: 'TAOBAO_SHANGOU_INSTORE', reason: '核销历史未确认' }] };
  const source = { id: 'report-1', platform: 'MEITUAN_CATERING', business_date: '2026-11-15', as_of: '2026-11-15T12:00:00Z', mode: 'MOCK', revision: 1, source_scope_id: 'source-1', metrics: { effective_verification_count: metric } };
  const report = { ...source, id: 'fusion:MOCK:2026-11-15', platform: 'ALL', as_of: null, source_scope_id: 'ALL', platform_breakdown: [source] };
  const html = renderToStaticMarkup(React.createElement(EvidenceDrawer, { report, metricKey: 'effective_verification_count', title: '有效核销券数', onClose() {} }));
  assert.match(html, /美团餐饮到店：撤销覆盖未验收/);
  assert.match(html, /淘宝闪购到店：核销历史未确认/);
  assert.doesNotMatch(html, /\[object Object\]|MEITUAN_CATERING|TAOBAO_SHANGOU_INSTORE/);
});

test('淘宝账单页签保留原始金额、中文白名单与单位限制，空数组仍展示页签', () => {
  const sourceReport = { id: 'taobao-report', platform: 'TAOBAO_SHANGOU_INSTORE', source_scope_id: 'taobao-source' };
  const base = { orders: [], verifications: [], after_sales: [], coverage: { bills: { quality: 'PARTIAL' } } };
  const data = { ...base, bills: [{ order_sub_type: 'IN_STORE_TICKET_SETTLE', bill_date_raw: '2026-11-15', ticket_digest: 'redacted-digest', sale_price_raw: '0012.345', settle_amount_raw: '9900', buyer_amount_raw: 0, unknown_sensitive: 'hidden-value', tenant_id: 'hidden-tenant' }] };
  const render = value => renderToStaticMarkup(React.createElement(EvidenceRecords, { data: value, sourceReport, metricKey: 'paid_sales_fen' }));
  const html = render(data);
  assert.match(html, /到店账单/);
  assert.match(html, /金额单位未确认，不计入支付\/核销指标/);
  assert.match(html, /账单销售价（原值）/);
  assert.match(html, /0012\.345/);
  assert.match(html, /9900/);
  assert.match(html, /部分数据/);
  assert.doesNotMatch(html, /¥|hidden-value|hidden-tenant|unknown_sensitive/);
  assert.match(render({ ...base, bills: [] }), /到店账单/);
  const douyin = renderToStaticMarkup(React.createElement(EvidenceRecords, { data, sourceReport: { ...sourceReport, platform: 'DOUYIN_LIFE' }, metricKey: 'paid_sales_fen' }));
  assert.doesNotMatch(douyin, /到店账单/);
});
