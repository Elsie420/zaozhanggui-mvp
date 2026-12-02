import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

async function moneyModule() {
  let source;
  try { source = await fs.readFile(new URL('./money.ts', import.meta.url), 'utf8'); }
  catch { return { parseYuan: () => undefined, fenToYuan: () => undefined }; }
  const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
  return import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
}

test('金额输入按十进制精确转换为分，并拒绝负数、超精度和非安全整数', async () => {
  const { parseYuan } = await moneyModule();
  assert.equal(parseYuan('0.29'), 29);
  assert.equal(parseYuan('39'), 3900);
  assert.equal(parseYuan('0012.01'), 1201);
  assert.equal(parseYuan(''), null);
  assert.equal(parseYuan('1.001'), null);
  assert.equal(parseYuan('-1'), null);
  assert.equal(parseYuan('900719925474099.99'), null);
});

test('整数分格式化保留两位小数，无浮点金额运算', async () => {
  const { fenToYuan } = await moneyModule();
  assert.equal(fenToYuan(29), '0.29');
  assert.equal(fenToYuan(3900), '39.00');
  assert.equal(fenToYuan(0), '0.00');
  assert.equal(fenToYuan(null), '—');
});
