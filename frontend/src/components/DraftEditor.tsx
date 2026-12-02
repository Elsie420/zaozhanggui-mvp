import { useState } from 'react';
import { api, errorMessage } from '../api';
import type { Draft } from '../types';
import { modeLabel, readable, statusLabel } from '../lib/format';
import { fenToYuan, margin, money, parseYuan } from '../lib/money';
import { Icon } from './Icon';
import { Badge, Drawer, ErrorBox } from './UI';

export function DraftEditor({ initialDraft, onClose, onChanged }: { initialDraft: Draft; onClose: () => void; onChanged: () => void }) {
  const [draft, setDraft] = useState(initialDraft);
  const [title, setTitle] = useState(initialDraft.content.title);
  const [description, setDescription] = useState(initialDraft.content.description);
  const [price, setPrice] = useState(fenToYuan(initialDraft.content.price_fen));
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [download, setDownload] = useState('');
  const dirty = title !== draft.content.title || description !== draft.content.description || price !== fenToYuan(draft.content.price_fen);
  const confirmed = draft.status.toUpperCase() === 'CONFIRMED';
  function apply(next: Draft) { setDraft(next); setTitle(next.content.title); setDescription(next.content.description); setPrice(fenToYuan(next.content.price_fen)); setDownload(''); onChanged(); }
  async function action(kind: string) {
    setError(''); setNotice(''); setBusy(kind);
    try {
      if (kind === 'save') {
        const fen = parseYuan(price);
        if (!title.trim() || title.trim().length > 60 || fen === null || fen <= 0) throw new Error('请填写 1 至 60 字标题及大于 0、最多两位小数的价格。');
        const next = await api.saveDraft(draft.id, draft.version, title.trim(), description.trim(), fen);
        apply(next); setNotice(next.validation.valid ? '当前版本已保存并通过内部校验。' : '修改已保存，当前版本未通过校验，请按提示调整。');
      } else if (kind === 'confirm') { apply(await api.confirm(draft)); setNotice('已确认当前版本，可导出供人工录入。'); }
      else if (kind === 'refresh') { apply(await api.draft(draft.id)); setNotice('已读取服务器的最新草稿版本。'); }
      else {
        const result = await api.export(draft);
        const url = new URL(result.download_url, window.location.origin);
        if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) throw new Error('服务返回的下载地址不属于本站，请联系管理员。');
        setDownload(url.pathname + url.search); setNotice('已生成当前确认版本的 Markdown 文件，点击下方链接下载。');
      }
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(''); }
  }
  const calculation = draft.calculation;
  return <Drawer title="审核套餐草稿" eyebrow="供人工录入来客 · 尚未发布" onClose={onClose} wide><div className="draft-meta"><Badge tone={confirmed ? 'green' : draft.validation.valid ? 'orange' : 'red'}>{statusLabel(draft.status)}</Badge><span className="small muted">{modeLabel(draft.mode)} · 版本 v{draft.version}</span><button className="text-button" disabled={!!busy} onClick={() => void action('refresh')}><Icon name="refresh" size={14} />读取最新版本</button></div><div className="calculation-strip"><div><span>食材包装总成本</span><strong>¥{money(calculation.total_cost_fen)}</strong></div><div><span>目标毛利率</span><strong>{margin(calculation.target_margin_bps)}</strong></div><div><span>最低售价</span><strong>¥{money(calculation.minimum_price_fen)}</strong></div></div><div className="draft-form"><label htmlFor="draft-title">套餐标题 <span className="muted small">内部上限 60 字</span></label><input id="draft-title" value={title} onChange={event => { setTitle(event.target.value); setDownload(''); }} maxLength={60} /><label htmlFor="draft-description">套餐说明</label><textarea id="draft-description" rows={6} value={description} onChange={event => { setDescription(event.target.value); setDownload(''); }} /><label htmlFor="draft-price">草稿售价（元）</label><input id="draft-price" className="price-input" inputMode="decimal" value={price} onChange={event => { setPrice(event.target.value); setDownload(''); }} /><p className="small muted">低于当前成本与目标率计算的最低售价，不能确认。</p></div>{!draft.validation.valid && <div className="validation-errors" role="status"><strong>当前保存版本未通过校验</strong>{draft.validation.errors.map((item, index) => <p key={index}>{readable(item)}</p>)}</div>}{dirty && <div className="warning-box">你有尚未保存的修改。先保存并重新校验，再确认当前版本。</div>}<ErrorBox message={error} />{notice && <div className="success-box" role="status"><Icon name="check" size={17} />{notice}</div>}<div className="draft-actions"><button className="button button-secondary" disabled={!!busy || !dirty} onClick={() => void action('save')}>{busy === 'save' ? '正在校验…' : '保存并重新校验'}</button><button className="button button-primary" disabled={!!busy || dirty || !draft.validation.valid || confirmed} onClick={() => void action('confirm')}><Icon name="check" size={17} />{busy === 'confirm' ? '正在确认…' : confirmed ? '当前版本已确认' : '确认当前版本'}</button></div><section className="export-panel"><div><Icon name="download" size={22} /><div><h3>留下一份有依据的经营草稿</h3><p>生成带版本和来源的 Markdown 文件，供人工录入来客。</p></div></div><button className="button button-secondary full" disabled={!!busy || dirty || !draft.validation.valid || !confirmed} onClick={() => void action('export')}>{busy === 'export' ? '正在生成文件…' : '导出已确认草稿'}<Icon name="download" size={17} /></button>{download && <a className="download-link" href={download} download><Icon name="download" size={17} />下载已生成的 Markdown 文件</a>}</section><details className="technical-details"><summary>查看版本与计算依据</summary><p>草稿：{draft.id}</p><p>当前内容哈希：{draft.content_hash}</p><p>数据源：{draft.source_scope_id}</p><pre>{readable(calculation)}</pre></details></Drawer>;
}
