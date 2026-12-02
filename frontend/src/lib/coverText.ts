type TextContext = Pick<CanvasRenderingContext2D, 'font' | 'measureText'>;

export function canvasTextWidth(context: TextContext, text: string) {
  const metrics = context.measureText(text);
  return Math.max(metrics.width, metrics.actualBoundingBoxRight || 0) + Math.max(0, metrics.actualBoundingBoxLeft || 0);
}

export function fitCanvasText(context: TextContext, text: string, maxWidth: number, maxLines: number, fontSize: number, weight: number, family: string) {
  const content = text.replace(/\s+/g, ' ').trim();
  let size = Math.max(1, Math.round(fontSize));
  let lines: string[] = [];
  do {
    context.font = `${weight} ${size}px ${family}`;
    lines = [];
    let line = '';
    for (const character of Array.from(content)) {
      if (line && canvasTextWidth(context, line + character) > maxWidth) {
        lines.push(line);
        line = character;
      } else line += character;
    }
    if (line) lines.push(line);
    if (lines.length <= maxLines && lines.every(value => canvasTextWidth(context, value) <= maxWidth)) break;
    size -= 1;
  } while (size > 0);
  return { lines, fontSize: Math.max(1, size) };
}

export function canvasTextInset(context: TextContext, text: string) {
  return Math.max(0, context.measureText(text).actualBoundingBoxLeft || 0);
}
