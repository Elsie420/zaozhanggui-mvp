import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { Icon } from './Icon';
import type { MediaCopy, MediaWork } from '../media';
import { canvasTextInset, fitCanvasText } from '../lib/coverText';

type CoverPlatform = 'xhs' | 'douyin' | 'bilibili' | 'square';
type CoverTemplate = 'editorial' | 'neon' | 'collage' | 'minimal' | 'sticker' | 'contrast';
type ImageAsset = { file: File; url: string };
type Palette = { main: string; accent: string; paper: string; dark: boolean };

const platforms: { id: CoverPlatform; label: string; size: string; width: number; height: number }[] = [
  { id: 'xhs', label: '小红书', size: '3:4', width: 900, height: 1200 },
  { id: 'douyin', label: '抖音', size: '9:16', width: 900, height: 1600 },
  { id: 'bilibili', label: 'B站', size: '16:9', width: 1600, height: 900 },
  { id: 'square', label: '方形', size: '1:1', width: 1080, height: 1080 },
];
const templates: { id: CoverTemplate; name: string; note: string; colors: Palette }[] = [
  { id: 'editorial', name: '杂志留白', note: '大标题 + 轻留白', colors: { main: '#ee6d3b', accent: '#f9d34e', paper: '#fff8ef', dark: false } },
  { id: 'neon', name: '夜市霓虹', note: '高饱和 + 发光字', colors: { main: '#b8f535', accent: '#fd4fa1', paper: '#191624', dark: true } },
  { id: 'collage', name: '拼贴手账', note: '贴纸 + 胶带 + 便签', colors: { main: '#e65c4f', accent: '#f4bd5a', paper: '#f4ead6', dark: false } },
  { id: 'minimal', name: '清爽菜单', note: '产品突出 + 小字信息', colors: { main: '#3a6c55', accent: '#ddad59', paper: '#f3f1e8', dark: false } },
  { id: 'sticker', name: '热门打卡', note: '圆章 + 夸张标题', colors: { main: '#ff705a', accent: '#72d8c3', paper: '#fff4e9', dark: false } },
  { id: 'contrast', name: '黑金招牌', note: '深底 + 金色焦点', colors: { main: '#d9aa5a', accent: '#f3e6c8', paper: '#1d2421', dark: true } },
];
const fonts = [
  { id: 'system', name: '小灶黑体', family: '"PingFang SC", "Microsoft YaHei", sans-serif' },
  { id: 'serif', name: '宋体杂志', family: '"Songti SC", "STSong", serif' },
  { id: 'mono', name: '像素等宽', family: 'ui-monospace, SFMono-Regular, Menlo, monospace' },
  { id: 'rounded', name: '圆润标题', family: '"Arial Rounded MT Bold", "PingFang SC", sans-serif' },
];

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}
function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('图片读取失败'));
    image.src = url;
  });
}
function clamp(value: number, min: number, max: number) { return Math.max(min, Math.min(max, value)); }
function hex(value: number) { return value.toString(16).padStart(2, '0'); }
function samplePalette(image: HTMLImageElement): Palette {
  const canvas = document.createElement('canvas');
  canvas.width = 36; canvas.height = 36;
  const context = canvas.getContext('2d');
  if (!context) return templates[0].colors;
  context.drawImage(image, 0, 0, 36, 36);
  const pixels = context.getImageData(0, 0, 36, 36).data;
  let r = 0; let g = 0; let b = 0; let luminance = 0; let count = 0;
  for (let index = 0; index < pixels.length; index += 16) {
    r += pixels[index]; g += pixels[index + 1]; b += pixels[index + 2];
    luminance += pixels[index] * .299 + pixels[index + 1] * .587 + pixels[index + 2] * .114;
    count += 1;
  }
  r = Math.round(r / count); g = Math.round(g / count); b = Math.round(b / count);
  const accent = `#${hex(clamp(Math.round(r * 1.2 + 25), 0, 255))}${hex(clamp(Math.round(g * .72 + 35), 0, 255))}${hex(clamp(Math.round(b * .45 + 28), 0, 255))}`;
  return { main: `#${hex(r)}${hex(g)}${hex(b)}`, accent, paper: luminance / count < 130 ? '#f8f3e5' : '#202522', dark: luminance / count < 130 };
}
function fitCover(context: CanvasRenderingContext2D, image: HTMLImageElement, x: number, y: number, width: number, height: number, radius = 0) {
  const ratio = Math.max(width / image.width, height / image.height);
  const sourceWidth = width / ratio; const sourceHeight = height / ratio;
  const sourceX = (image.width - sourceWidth) / 2; const sourceY = (image.height - sourceHeight) / 2;
  context.save();
  if (radius) { context.beginPath(); context.roundRect(x, y, width, height, radius); context.clip(); }
  context.drawImage(image, sourceX, sourceY, sourceWidth, sourceHeight, x, y, width, height);
  context.restore();
}
function drawRoundRect(context: CanvasRenderingContext2D, x: number, y: number, width: number, height: number, radius: number) {
  context.beginPath(); context.roundRect(x, y, width, height, radius);
}

export function CoverStudio({ copy, onCopyChange, onGenerated }: { copy: MediaCopy; onCopyChange: (next: MediaCopy) => void; onGenerated: (work: MediaWork) => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [platform, setPlatform] = useState<CoverPlatform>('xhs');
  const [template, setTemplate] = useState<CoverTemplate>('editorial');
  const [fontId, setFontId] = useState('system');
  const [fontFile, setFontFile] = useState<File | null>(null);
  const [background, setBackground] = useState<ImageAsset | null>(null);
  const [subject, setSubject] = useState<ImageAsset | null>(null);
  const [reference, setReference] = useState<ImageAsset | null>(null);
  const [referenceInfo, setReferenceInfo] = useState('上传参考图后，浏览器会提取主色和明暗关系');
  const [palette, setPalette] = useState<Palette | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [resultUrl, setResultUrl] = useState('');
  const selectedPlatform = platforms.find(item => item.id === platform) ?? platforms[0];
  const selectedTemplate = templates.find(item => item.id === template) ?? templates[0];
  const selectedFont = fontId === 'uploaded' ? { family: 'XiaozaoUploadedFont' } : (fonts.find(item => item.id === fontId) ?? fonts[0]);
  const activePalette = palette ?? selectedTemplate.colors;
  const objectUrls = useRef(new Set<string>());

  useEffect(() => () => objectUrls.current.forEach(url => URL.revokeObjectURL(url)), []);
  useEffect(() => {
    if (!fontFile) return;
    let cancelled = false;
    void readFile(fontFile).then(async url => {
      if (cancelled) return;
      const face = new FontFace('XiaozaoUploadedFont', `url(${url})`);
      await face.load();
      if (!cancelled) { document.fonts.add(face); setFontId('uploaded'); }
    }).catch(() => setNotice('字体文件读取失败，已继续使用默认字体。'));
    return () => { cancelled = true; };
  }, [fontFile]);
  useEffect(() => { void drawCover(); }, [platform, template, fontId, copy.title, copy.selling_points, copy.price_text, background?.url, subject?.url, activePalette]);

  async function drawCover() {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const width = selectedPlatform.width; const height = selectedPlatform.height;
    canvas.width = width; canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) return;
    const colors = activePalette;
    context.clearRect(0, 0, width, height);
    if (background) {
      try { fitCover(context, await loadImage(background.url), 0, 0, width, height); context.fillStyle = colors.dark ? 'rgba(13,15,15,.35)' : 'rgba(255,248,239,.15)'; context.fillRect(0, 0, width, height); }
      catch { drawBackground(context, width, height, colors); }
    } else drawBackground(context, width, height, colors);
    const image = subject ? await loadImage(subject.url).catch(() => null) : null;
    const scale = width / 900;
    const pad = Math.round(58 * scale);
    if (image) {
      const imageWidth = width * (selectedPlatform.id === 'bilibili' ? .47 : .7);
      const imageHeight = height * (selectedPlatform.id === 'bilibili' ? .84 : .54);
      const imageX = selectedPlatform.id === 'bilibili' ? width - imageWidth - pad : width * .16;
      const imageY = selectedPlatform.id === 'bilibili' ? height * .09 : height * .36;
      context.save(); context.shadowColor = 'rgba(0,0,0,.22)'; context.shadowBlur = 24 * scale; context.shadowOffsetY = 12 * scale;
      fitCover(context, image, imageX, imageY, imageWidth, imageHeight, 24 * scale); context.restore();
      if (template === 'collage' || template === 'sticker') { context.fillStyle = colors.accent; context.globalAlpha = .9; context.fillRect(imageX - 14 * scale, imageY + 25 * scale, 7 * scale, imageHeight * .72); context.globalAlpha = 1; }
    }
    drawTemplate(context, width, height, scale, colors, copy, template, selectedPlatform.id, selectedFont.family);
    setResultUrl(canvas.toDataURL('image/png'));
  }
  function drawBackground(context: CanvasRenderingContext2D, width: number, height: number, colors: Palette) {
    const gradient = context.createLinearGradient(0, 0, width, height);
    gradient.addColorStop(0, colors.paper); gradient.addColorStop(.58, colors.paper); gradient.addColorStop(1, colors.main);
    context.fillStyle = gradient; context.fillRect(0, 0, width, height);
    context.globalAlpha = colors.dark ? .18 : .1; context.strokeStyle = colors.accent; context.lineWidth = Math.max(2, width / 200);
    for (let x = -height; x < width + height; x += width / 8) { context.beginPath(); context.moveTo(x, 0); context.lineTo(x + height, height); context.stroke(); }
    context.globalAlpha = 1;
  }
  function drawTemplate(context: CanvasRenderingContext2D, width: number, height: number, scale: number, colors: Palette, text: MediaCopy, mode: CoverTemplate, platformId: CoverPlatform, family: string) {
    const pad = Math.round(58 * scale); const titleSize = Math.round((platformId === 'bilibili' ? 68 : 76) * scale);
    const ink = colors.dark ? '#fff9e9' : '#1d2822'; const secondary = colors.dark ? '#d9e2cb' : '#526456';
    context.textBaseline = 'top'; context.textAlign = 'left';
    const maxTitle = platformId === 'bilibili' ? width * .48 : width - pad * 2;
    const titleLayout = fitCanvasText(context, text.title || '今天吃点好的', maxTitle, platformId === 'bilibili' ? 2 : 3, titleSize, 800, family);
    let titleY = pad * 1.15;
    if (mode === 'neon' || mode === 'contrast') { context.shadowColor = colors.accent; context.shadowBlur = 16 * scale; }
    context.fillStyle = ink; titleLayout.lines.forEach(line => { context.fillText(line, pad + canvasTextInset(context, line), titleY); titleY += titleLayout.fontSize * 1.05; }); context.shadowBlur = 0;
    const description = text.selling_points || '现点现做 · 热气上桌 · 一口就记住';
    const descriptionLayout = fitCanvasText(context, description, maxTitle, 2, 24 * scale, 500, family);
    context.fillStyle = secondary;
    descriptionLayout.lines.forEach((line, index) => context.fillText(line, pad + canvasTextInset(context, line), titleY + 24 * scale + index * descriptionLayout.fontSize * 1.4));
    const tagY = height - pad * 1.14;
    context.font = `700 ${Math.round(21 * scale)}px ${family}`;
    const tag = platformId === 'xhs' ? '小店今日份' : platformId === 'douyin' ? '本地好味道' : platformId === 'bilibili' ? '吃饭研究所' : '今日推荐';
    context.fillStyle = colors.main; drawRoundRect(context, pad, tagY, 155 * scale, 45 * scale, 23 * scale); context.fill();
    context.fillStyle = colors.dark ? '#1b211e' : '#fffaf0'; context.fillText(tag, pad + 18 * scale, tagY + 10 * scale);
    if (text.price_text) { context.fillStyle = colors.accent; drawRoundRect(context, width - pad - 250 * scale, tagY - 4 * scale, 250 * scale, 54 * scale, 27 * scale); context.fill(); context.fillStyle = colors.dark ? '#1b211e' : '#32271d'; context.font = `800 ${Math.round(25 * scale)}px ${family}`; context.fillText(text.price_text.slice(0, 15), width - pad - 228 * scale, tagY + 9 * scale); }
    context.font = `600 ${Math.round(17 * scale)}px ${family}`; context.fillStyle = secondary; context.fillText('XIAOZAO / FOOD NOTE', pad, height - pad * .48);
    if (mode === 'editorial') { context.fillStyle = colors.accent; context.globalAlpha = .95; context.beginPath(); context.arc(width - pad * .9, pad * 1.05, 38 * scale, 0, Math.PI * 2); context.fill(); context.globalAlpha = 1; context.fillStyle = '#1d2822'; context.font = `900 ${Math.round(17 * scale)}px ${family}`; context.fillText('好吃', width - pad * .9 - 16 * scale, pad * 1.05 - 9 * scale); }
    if (mode === 'collage' || mode === 'sticker') { context.save(); context.translate(width - pad * 1.25, height * .2); context.rotate(-.12); context.fillStyle = '#fffdf5'; context.shadowColor = 'rgba(0,0,0,.14)'; context.shadowBlur = 10 * scale; drawRoundRect(context, -100 * scale, -40 * scale, 200 * scale, 80 * scale, 4 * scale); context.fill(); context.shadowBlur = 0; context.fillStyle = colors.main; context.font = `800 ${Math.round(23 * scale)}px ${family}`; context.fillText('今日开饭！', -76 * scale, -12 * scale); context.restore(); }
  }
  async function setAsset(event: ChangeEvent<HTMLInputElement>, setter: (asset: ImageAsset | null) => void) {
    const file = event.target.files?.[0]; event.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) { setNotice('请上传 JPG、PNG 或 WebP 图片。'); return; }
    const url = URL.createObjectURL(file); objectUrls.current.add(url); setter({ file, url }); setNotice('');
    return url;
  }
  async function analyzeReference(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]; event.target.value = '';
    if (!file) return;
    if (!file.type.startsWith('image/')) { setNotice('参考图需要是图片文件。'); return; }
    const url = URL.createObjectURL(file); objectUrls.current.add(url); setReference({ file, url });
    try { const image = await loadImage(url); const next = samplePalette(image); setPalette(next); setReferenceInfo(`已识别：${next.dark ? '深色氛围' : '明亮氛围'} · 主色 ${next.main} · 文字区域建议上方留白`); setNotice('参考图风格已应用到当前封面。'); }
    catch { setReferenceInfo('参考图读取失败，仍可使用模板生成。'); }
  }
  async function generate() {
    const canvas = canvasRef.current; if (!canvas || busy) return;
    setBusy(true); setNotice('正在整理画面并导出 PNG…');
    await new Promise(resolve => setTimeout(resolve, 160));
    const output = canvas.toDataURL('image/png'); setResultUrl(output);
    const work: MediaWork = { id: `local-cover-${crypto.randomUUID()}`, kind: 'image', status: 'succeeded', can_retry: false, progress: null, error: null, created_at: new Date().toISOString(), assets: [], output_url: output, cover_url: null, title: copy.title.trim() || '小灶封面', selling_points: copy.selling_points, price_text: copy.price_text };
    onGenerated(work); setNotice('封面已生成，可以在右侧预览并下载。'); setBusy(false);
  }
  return <div className="cover-studio">
    <div className="cover-studio-intro"><div><span className="eyebrow">本地封面工作室</span><h2>做一张更像你店的封面</h2><p>选择平台和视觉模板，上传参考图后在浏览器本地分析风格并生成 PNG。</p></div><span className="cover-local-badge"><Icon name="shield" size={15} />本地处理</span></div>
    <div className="cover-platforms" role="radiogroup" aria-label="发布平台">{platforms.map(item => <button type="button" key={item.id} className={platform === item.id ? 'active' : ''} onClick={() => setPlatform(item.id)}><strong>{item.label}</strong><span>{item.size}</span></button>)}</div>
    <div className="cover-template-row"><div className="cover-section-label"><strong>视觉模板</strong><span>多种网感构图</span></div><div className="cover-template-grid">{templates.map(item => <button type="button" key={item.id} className={`cover-template cover-template-${item.id} ${template === item.id ? 'active' : ''}`} onClick={() => { setTemplate(item.id); if (!reference) setPalette(null); }}><span style={{ background: `linear-gradient(135deg, ${item.colors.main}, ${item.colors.accent})` }} /><strong>{item.name}</strong><small>{item.note}</small></button>)}</div></div>
    <div className="cover-fields"><label><span>参考封面图</span><small>{referenceInfo}</small><span className="cover-upload"><Icon name="spark" size={16} />上传并分析<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => void analyzeReference(event)} /></span></label><label><span>背景图</span><small>可选，自动裁切成平台比例</small><span className="cover-upload"><Icon name="plus" size={16} />{background ? '更换背景图' : '上传背景图'}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => void setAsset(event, setBackground)} /></span></label><label><span>主体图</span><small>可选，适合菜品或人物抠图素材</small><span className="cover-upload"><Icon name="plus" size={16} />{subject ? '更换主体图' : '上传主体图'}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => void setAsset(event, setSubject)} /></span></label></div>
    <div className="cover-copy-grid"><label>标题文案<input maxLength={40} value={copy.title} placeholder="例如：来一份招牌双人餐" onChange={event => onCopyChange({ ...copy, title: event.target.value })} /></label><label>价格贴纸<input maxLength={30} value={copy.price_text} placeholder="例如：双人餐 59.9 元" onChange={event => onCopyChange({ ...copy, price_text: event.target.value })} /></label><label className="cover-copy-wide">副标题与卖点<textarea rows={2} maxLength={150} value={copy.selling_points} placeholder="现点现做 · 热气上桌 · 一口就记住" onChange={event => onCopyChange({ ...copy, selling_points: event.target.value })} /></label></div>
    <div className="cover-font-row"><label><span>标题字体</span><select value={fontId === 'uploaded' ? 'system' : fontId} onChange={event => setFontId(event.target.value)}>{fonts.map(font => <option key={font.id} value={font.id}>{font.name}</option>)}</select></label><label><span>上传字体</span><span className="cover-upload cover-upload-inline">{fontFile ? fontFile.name : 'TTF / OTF 字体'}<input type="file" accept=".ttf,.otf,.woff,.woff2" onChange={event => setFontFile(event.target.files?.[0] ?? null)} /></span></label><button type="button" className="button button-primary cover-generate" disabled={!copy.title.trim() || busy} onClick={() => void generate()}><Icon name="spark" size={17} />{busy ? '正在生成…' : '生成这张封面'}</button></div>
    {notice && <p className="cover-notice" role="status">{notice}</p>}
    <div className="cover-canvas-wrap"><canvas ref={canvasRef} aria-label="封面预览" />{resultUrl && <a className="button button-secondary cover-download" href={resultUrl} download={`xiaozao-${platform}.png`}><Icon name="download" size={16} />下载 PNG</a>}</div>
  </div>;
}
