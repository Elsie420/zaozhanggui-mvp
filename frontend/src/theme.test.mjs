import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./theme.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext },
});
const theme = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('无效或缺失的主题偏好回退到清雅绿', () => {
  assert.deepEqual(theme.parseThemePreference(null), theme.DEFAULT_THEME_PREFERENCE);
  assert.deepEqual(theme.parseThemePreference('{bad json'), theme.DEFAULT_THEME_PREFERENCE);
  assert.deepEqual(theme.parseThemePreference(JSON.stringify({ mode: 'custom', customColor: 'red' })), theme.DEFAULT_THEME_PREFERENCE);
});

test('主题偏好可保存和读取自定义暖色画布及其基础主题', () => {
  const values = new Map();
  const storage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  };
  const preference = { mode: 'custom', customColor: '#B96842', customBase: 'warm' };
  theme.saveThemePreference(storage, preference);
  assert.deepEqual(theme.readThemePreference(storage), { mode: 'custom', customColor: '#b96842', customBase: 'warm' });
});

test('应用偏好时根节点统一接收配色和自定义画布色', () => {
  const root = { dataset: {}, style: { values: new Map(), setProperty(key, value) { this.values.set(key, value); } } };
  theme.applyThemePreference({ mode: 'custom', customColor: '#c57b42', customBase: 'warm' }, root);
  assert.equal(root.dataset.theme, 'warm');
  assert.equal(root.dataset.canvas, 'custom');
  assert.equal(root.style.values.get('--custom-canvas-color'), '#c57b42');
});
