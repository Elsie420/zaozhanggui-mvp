import type { ChatCard, ChatMessage } from '../chat';
import { chatPending, safeExportUrl } from '../chat';
import type { Draft, Product, Report, Task } from '../types';
import { dateTime, modeLabel, qualityLabel, statusLabel } from '../lib/format';
import { money, margin } from '../lib/money';
import { platformLabel } from '../lib/platform';
import { Icon } from './Icon';

interface Actions {
  busy: boolean;
  onConfirm: (id: string) => void;
  onChoose: (text: string) => void;
  onDraft: (id: string) => void;
  onReport: (report: Report) => void;
}

function BusinessCard({ card, busy, onConfirm, onChoose, onDraft, onReport }: Actions & { card: ChatCard }) {
  const data = card.data ?? {};
  if (card.type === 'action') {
    const expiry = typeof data.expires_at === 'string' ? Date.parse(data.expires_at) : NaN;
    const expired = !Number.isFinite(expiry) || expiry <= Date.now();
    const used = ['confirmed', 'executed', 'succeeded'].includes(String(data.status ?? ''));
    return <section className="chat-business-card chat-action-card"><h3><Icon name="shield" size={17} />{card.title ?? '请核对本次变更'}</h3><p>{String(data.summary ?? '请核对下方变更后再确认。')}</p>
      {data.preview && typeof data.preview === 'object' ? <Preview value={data.preview as Record<string, unknown>} /> : null}
      <div className="chat-card-footer"><small>{used ? '本操作已确认' : expired ? '已过期，请重新生成预览' : `有效至 ${dateTime(String(data.expires_at))}`}</small><button className="button button-primary" disabled={busy || expired || used || typeof data.action_id !== 'string'} onClick={() => onConfirm(String(data.action_id))}>{used ? '已确认' : expired ? '已过期' : '确认此操作'}</button></div></section>;
  }
  if (card.type === 'choices') {
    const options = Array.isArray(data.options) ? data.options as { id: string; label: string; text: string }[] : [];
    return <section className="chat-business-card"><h3>{card.title ?? '请选择对应对象'}</h3><div className="chat-choice-list">{options.map(option => <button className="button button-secondary" key={option.id} disabled={busy || !option.text} onClick={() => onChoose(option.text)}>{option.label}</button>)}</div></section>;
  }
  if (card.type === 'report') {
    const report = (data.report ?? data) as unknown as Report;
    if (!report.metrics) return <section className="chat-business-card"><h3>{card.title ?? '经营数据'}</h3><p>当前没有可展示的日报。</p></section>;
    return <section className="chat-business-card"><h3><Icon name="chart" size={17} />{card.title ?? '经营日报'}</h3><p className="chat-card-meta">{report.business_date} · {platformLabel(report.platform)} · {modeLabel(report.mode)} · {qualityLabel(report.quality)}</p><dl className="chat-metrics">{[
      ['paid_sales_fen', '支付销售额', true], ['paid_order_count', '支付订单数', false], ['effective_verification_amount_fen', '有效核销金额', true],
    ].map(([key, label, amount]) => { const metric = report.metrics[String(key)]; return <div key={String(key)}><dt>{String(label)}</dt><dd>{metric?.value == null ? '暂不可用' : amount ? `¥${money(metric.value)}` : String(metric.value)}<small>{qualityLabel(metric?.quality)}</small></dd></div>; })}</dl>
      <button className="text-button" onClick={() => onReport(report)}>查看这份日报依据<Icon name="arrow" size={15} /></button></section>;
  }
  if (card.type === 'product') {
    const product = (data.product ?? data) as unknown as Product;
    return <section className="chat-business-card"><h3><Icon name="package" size={17} />{product.name ?? card.title ?? '套餐资料'}</h3><p className="chat-card-meta">{platformLabel(product.platform)} · {statusLabel(product.support_status)}</p><dl className="chat-metrics"><div><dt>参考售价</dt><dd>{product.package_input ? `¥${money(product.package_input.reference_price_fen)}` : '待补录'}</dd></div><div><dt>食材包装成本</dt><dd>{product.cost?.total_cost_fen != null ? `¥${money(product.cost.total_cost_fen)}` : '待补录'}</dd></div><div><dt>目标毛利</dt><dd>{product.package_input ? margin(product.package_input.target_margin_bps) : '待补录'}</dd></div></dl>{product.draft && <button className="text-button" onClick={() => onDraft(product.draft!.id)}>打开该套餐草稿<Icon name="arrow" size={15} /></button>}</section>;
  }
  if (card.type === 'draft') {
    const draft = (data.draft ?? data) as unknown as Draft;
    return <section className="chat-business-card"><h3><Icon name="receipt" size={17} />{draft.content?.title ?? card.title ?? '套餐草稿'} <small>v{draft.version}</small></h3><p className="chat-card-meta">{statusLabel(draft.status)} · 内部草稿</p><div className="chat-draft-price">¥{money(draft.content?.price_fen)}<small>食材包装毛利 {margin(draft.calculation?.draft_margin_bps)}</small></div><p>{draft.content?.description}</p><button className="text-button" disabled={!draft.id} onClick={() => onDraft(draft.id)}>核对这份草稿<Icon name="arrow" size={15} /></button></section>;
  }
  if (card.type === 'tasks') {
    const tasks = (Array.isArray(data.tasks) ? data.tasks : []) as (Task & { platform?: string })[];
    return <section className="chat-business-card"><h3><Icon name="clock" size={17} />{card.title ?? '经营任务'}</h3>{tasks.map((task, index) => <div className="chat-task-row" key={task.task_id ?? index}><span>{task.platform ? platformLabel(task.platform) : task.task_type === 'propose_package' ? '套餐测算' : '经营同步'}</span><strong>{statusLabel(task.status)}</strong></div>)}</section>;
  }
  if (card.type === 'export') {
    const url = safeExportUrl(data.download_url);
    return <section className="chat-business-card"><h3><Icon name="download" size={17} />{card.title ?? '草稿导出'}</h3><p>这是供人工录入的内部资料，发布前请核对。</p>{url && <a className="button button-secondary" href={url} download>下载本次导出<Icon name="download" size={15} /></a>}</section>;
  }
  return null;
}

function Preview({ value }: { value: Record<string, unknown> }) {
  const fields: Record<string, string> = { title: '标题', description: '说明', price_fen: '售价', package_name: '套餐名称', reference_price_fen: '参考售价', packaging_cost_fen: '包装成本', target_margin_bps: '目标毛利', single_sku_confirmed: '单 SKU 已确认' };
  return <dl className="chat-preview">{Object.entries(fields).filter(([key]) => key in value).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{key.endsWith('_fen') ? `¥${money(Number(value[key]))}` : key.endsWith('_bps') ? margin(Number(value[key])) : typeof value[key] === 'boolean' ? value[key] ? '是' : '否' : String(value[key])}</dd></div>)}{Array.isArray(value.contents) && (value.contents as { name: string; quantity: number; unit_ingredient_cost_fen: number }[]).map((item, index) => <div key={`item-${index}`}><dt>{item.name} × {item.quantity}</dt><dd>单份成本 ¥{money(item.unit_ingredient_cost_fen)}</dd></div>)}</dl>;
}

export function ChatMessageView({ message, ...actions }: Actions & { message: ChatMessage }) {
  const pending = chatPending(message);
  const fallback = /rule|regex|fallback/i.test(message.execution_mode ?? '');
  return <article className={`chat-message chat-message-${message.role}`} aria-label={message.role === 'user' ? '我的消息' : '小灶回复'}>
    <div className="chat-message-avatar"><Icon name={message.role === 'user' ? 'home' : 'leaf'} size={20} /></div>
    <div className="chat-message-body"><div className="chat-message-byline"><strong>{message.role === 'user' ? '掌柜' : '小灶'}</strong><time>{dateTime(message.created_at)}</time><span>{platformLabel(message.platform)} · {modeLabel(message.mode)}</span></div>
      <div className="chat-message-text">{message.text}</div>
      {pending && <div className="chat-progress" role="status"><span className="spinner" />{message.status === 'queued' ? '已接收，等待后台执行' : message.status === 'waiting' ? '等待经营任务完成' : '正在处理，请稍候'}</div>}
      {(message.cards ?? []).map((card, index) => <BusinessCard {...actions} busy={actions.busy || pending} card={card} key={`${card.type}-${index}`} />)}
      {message.role === 'assistant' && !pending && <div className="chat-execution-mode"><Icon name="shield" size={13} />{fallback ? '规则兜底' : message.execution_mode ? '模型处理' : '业务结果'}{message.fallback_reason && <span> · {message.fallback_reason}</span>}{['failed', 'blocked', 'timed_out'].includes(message.status) && <span> · {statusLabel(message.status)}</span>}</div>}
    </div>
  </article>;
}
