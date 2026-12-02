import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import ts from 'typescript';

const source = await fs.readFile(new URL('./coverText.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.ESNext } });
const { fitCanvasText, canvasTextWidth, canvasTextInset } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

function context() {
  return {
    font: '',
    measureText(text) {
      const size = Number(this.font.match(/ (\d+)px /)?.[1] || 1);
      return { width: Array.from(text).length * size, actualBoundingBoxLeft: 3, actualBoundingBoxRight: Array.from(text).length * size + 2 };
    },
  };
}

test('封面长标题缩小后完整保留，每行字形位于可用宽度内', () => {
  const canvas = context();
  const title = '今日招牌现炒小馆'.repeat(5);
  const result = fitCanvasText(canvas, title, 784, 3, 76, 800, 'sans-serif');
  assert.equal(result.lines.join(''), title);
  assert.ok(result.lines.length <= 3);
  assert.ok(result.fontSize < 76);
  assert.ok(result.lines.every(line => canvasTextWidth(canvas, line) <= 784));
  assert.equal(canvasTextInset(canvas, result.lines[0]), 3);
});

test('横版长副标题完整保留，换行内容合并后仍能排入两行', () => {
  const canvas = context();
  const content = '现点现做热气上桌一口就记住'.repeat(10);
  const result = fitCanvasText(canvas, `${content}\n 招牌推荐`, 768, 2, 43, 500, 'serif');
  assert.equal(result.lines.join(''), `${content} 招牌推荐`);
  assert.ok(result.lines.length <= 2);
  assert.ok(result.lines.every(line => canvasTextWidth(canvas, line) <= 768));
});
