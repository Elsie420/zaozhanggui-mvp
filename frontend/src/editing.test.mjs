import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./media.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const { editPlanError, hasSavedMediaPreferences } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);
const segment = { asset_id: 'merchant-asset', input_start: 1, duration: 4, tag: 'dish', label: '菜品特写' };
const plan = { duration_seconds: 4, segments: [segment], subtitles: [{ start: 0, end: 3, text: '刚出锅' }], subtitle_style: 'bold', music_source: 'original' };

test('清空记忆后版本递增不会误显示已保存，并兼容旧响应', () => {
  const preferences = { mode: 'dish', duration_seconds: 20, subtitle_style: 'bold', music_source: 'original' };
  assert.equal(hasSavedMediaPreferences(null), false);
  assert.equal(hasSavedMediaPreferences({ version: 5, saved: false, preferences, notes: '' }), false);
  assert.equal(hasSavedMediaPreferences({ version: 5, saved: true, preferences, notes: '' }), true);
  assert.equal(hasSavedMediaPreferences({ version: 5, preferences, notes: '   ' }), false);
  assert.equal(hasSavedMediaPreferences({ version: 5, preferences, notes: '不要拍到人脸' }), true);
  assert.equal(hasSavedMediaPreferences({ version: 5, preferences: { ...preferences, mode: 'talking' }, notes: '' }), true);
});

test('剪辑调整按镜头累计时长校验，拒绝空计划与超长短片', () => {
  assert.equal(editPlanError(plan), '');
  assert.match(editPlanError({ ...plan, segments: [] }), /3 至 60/);
  assert.match(editPlanError({ ...plan, segments: [{ ...segment, duration: 61 }] }), /3 至 60/);
  assert.match(editPlanError({ ...plan, segments: [{ ...segment, duration: Number.NaN }] }), /3 至 60/);
});

test('镜头起点和时长须有效，字幕必须处于成片时间内', () => {
  assert.match(editPlanError({ ...plan, segments: [{ ...segment, input_start: -1 }] }), /起点/);
  assert.match(editPlanError({ ...plan, segments: [segment, { ...segment, duration: -1 }] }), /0.4 至 60/);
  assert.match(editPlanError({ ...plan, segments: [segment, { ...segment, duration: 0.2 }] }), /0.4 至 60/);
  assert.match(editPlanError({ ...plan, segments: [{ ...segment, input_start: 601 }] }), /起点/);
  assert.match(editPlanError({ ...plan, segments: Array.from({ length: 41 }, () => ({ ...segment, duration: 0.5 })) }), /40 个镜头/);
  assert.match(editPlanError({ ...plan, subtitles: [{ start: 2, end: 1, text: '标题' }] }), /字幕结束时间/);
  assert.match(editPlanError({ ...plan, subtitles: [{ start: 0, end: 5, text: '标题' }] }), /总时长/);
  assert.equal(editPlanError({ ...plan, subtitles: [] }), '');
});
