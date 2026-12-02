import { useState } from 'react';
import { api, errorMessage } from '../api';
import type { Connection, DataMode, Draft, Page, Product, Task } from '../types';
import { Icon } from '../components/Icon';
import { Badge, EmptyState, ErrorBox } from '../components/UI';
import { CostEditor } from '../components/CostEditor';
import { DraftEditor } from '../components/DraftEditor';
import { margin, money } from '../lib/money';
import { statusLabel } from '../lib/format';
import { platformLabel, supportsCost } from '../lib/platform';
import { CostingPage } from './CostingPage';
import '../package-workspace.css';

type ProductsPageProps = { products: Product[]; drafts: Draft[]; connection: Connection | null; mode: DataMode; storeId: string; onRefresh: () => void; onTask: (task: Task, retry: () => Promise<Task>, page: Page) => void; onNavigate: (page: Page) => void };

export function ProductsPage(props: ProductsPageProps) {
  const [view, setView] = useState<'costing' | 'drafts'>(() => {
    try { return sessionStorage.getItem('zzg.package.view') === 'drafts' ? 'drafts' : 'costing'; }
    catch { return 'costing'; }
  });
  function switchView(next: 'costing' | 'drafts') {
    setView(next);
    try { sessionStorage.setItem('zzg.package.view', next); } catch { /* View preference is optional. */ }
  }
  return <div className="package-workspace" data-view={view}>
    <div className="tabs package-workspace-tabs" aria-label="套餐工作区">
      <button type="button" className={view === 'costing' ? 'active' : ''} aria-pressed={view === 'costing'} onClick={() => switchView('costing')}><Icon name="chart" size={16} />成本与利润</button>
      <button type="button" className={view === 'drafts' ? 'active' : ''} aria-pressed={view === 'drafts'} onClick={() => switchView('drafts')}><Icon name="package" size={16} />平台套餐草稿</button>
    </div>
    {view === 'costing' ? <CostingPage products={props.products} storeId={props.storeId} /> : <LegacyProductsPage {...props} />}
  </div>;
}

function LegacyProductsPage({ products, drafts, connection, mode, onRefresh, onTask, onNavigate }: ProductsPageProps) {
  const [editing, setEditing] = useState<Product | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('all');
  async function propose(product: Product) { setBusy(product.id); setError(''); const retry = () => api.propose(product.id); try { onTask(await retry(), retry, 'products'); } catch (reason) { setError(errorMessage(reason)); } finally { setBusy(''); } }
  const visible = filter === 'all' ? products : products.filter(product => filter === 'missing' ? !product.package_input : drafts.some(item => item.product_id === product.id) || !!product.draft);
  return <><div className="page-heading"><div><span className="eyebrow">每份套餐，先算清再决定</span><h1>套餐与草稿<span className="heading-dot">.</span></h1><p>让每次调价有成本依据，把经营想法变成可核对的草稿。</p></div><span className="pill-note"><Icon name="shield" size={16} />内部草稿 · 尚未发布</span></div><div className="workflow-banner"><div><span className="workflow-step">01</span><span>补录套餐成本</span></div><Icon name="chevron" size={16} /><div><span className="workflow-step">02</span><span>生成规则建议</span></div><Icon name="chevron" size={16} /><div><span className="workflow-step">03</span><span>编辑并确认版本</span></div><Icon name="chevron" size={16} /><div><span className="workflow-step">04</span><span>导出人工录入</span></div></div><ErrorBox message={error} /><div className="list-heading"><div className="tabs">{[['all', '全部套餐'], ['missing', '待补资料'], ['draft', '已有草稿']].map(([value, text]) => <button key={value} onClick={() => setFilter(value)} className={filter === value ? 'active' : ''}>{text}{value === 'all' && <span>{products.length}</span>}</button>)}</div><span className="small muted">平台商品分开显示 · 仅抖音单 SKU 支持测算</span></div>{!visible.length ? <section className="card"><EmptyState icon="package" title={products.length ? '当前没有这类套餐' : connection?.active_source ? '暂时没有可展示的套餐' : '先连接门店，读取本店套餐'} action={!products.length && <button className="button button-secondary" onClick={() => onNavigate('connection')}>前往商家连接<Icon name="arrow" size={17} /></button>}>{products.length ? '可以切换到全部套餐，继续查看或补录资料。' : connection?.active_source?.scenario === 'empty-store' ? '这是已完成同步的空店场景，没有商品与草稿。' : '先同步平台商品，再补录套餐构成、参考售价和食材包装成本。'}</EmptyState></section> : <div className="product-grid">{visible.map(product => { const input = product.package_input; const cost = product.cost; const currentDraft = drafts.find(item => item.product_id === product.id) ?? product.draft; const unsupported = !supportsCost(product); const otherPlatform = (product.platform ?? 'DOUYIN_LIFE') !== 'DOUYIN_LIFE'; return <article className="card product-card" key={product.id}><div className="product-card-top"><span className="product-illustration"><Icon name="package" size={31} /></span><Badge tone={unsupported ? 'orange' : 'neutral'}>{otherPlatform ? '暂不支持成本草稿' : statusLabel(product.support_status)}</Badge></div><h2>{product.name}</h2><p className="product-platform-id">{platformLabel(product.platform)} · 商品 ID {product.platform_product_id}</p><div className="product-costs"><div><span>参考售价</span><strong>{input ? `¥${money(input.reference_price_fen)}` : '待补录'}</strong></div><div><span>食材包装成本</span><strong>{cost?.total_cost_fen !== undefined ? `¥${money(cost.total_cost_fen)}` : '待确认'}</strong></div><div><span>当前毛利率</span><strong>{margin(cost?.current_margin_bps ?? product.proposal?.current_margin_bps)}</strong></div></div>{input ? <p className="product-source"><Icon name="receipt" size={14} />{mode === 'MOCK' ? '示例成本，非真实门店成本' : '成本来自掌柜确认的套餐资料'}</p> : <p className="product-source orange-text"><Icon name="help" size={14} />补齐菜品、成本和售价后，才可测算</p>}{product.proposal && <div className="proposal-note"><Icon name="spark" size={17} /><span>{product.proposal.reason ?? product.proposal.message ?? (product.proposal.recommended_price_fen ? `成本底线方案：¥${money(product.proposal.recommended_price_fen)}` : product.proposal.recommended_price_fen === null ? '当前参考售价已达到目标，无需调价。' : '请查看测算任务结果')}</span></div>}{unsupported && <p className="small orange-text">{otherPlatform ? '本平台仅展示渠道商品。成本测算与草稿尚不支持，不自动补造 SKU、成本或跨平台合并同名套餐。' : '当前商品类型或 SKU 信息不完整；请以受支持范围为准。'}</p>}<div className="product-actions"><button className="button button-secondary" disabled={otherPlatform} onClick={() => setEditing(product)}>{input ? '修改资料与成本' : '补录资料与成本'}</button><button className="button button-primary" disabled={unsupported || !input || !input.single_sku_confirmed || busy === product.id} onClick={() => void propose(product)}><Icon name="spark" size={16} />{busy === product.id ? '提交中…' : '运行测算'}</button></div>{currentDraft && !otherPlatform && <button className="open-draft" onClick={() => setDraft(currentDraft)}><span><Icon name="receipt" size={17} />套餐优化草稿 <span className="muted">v{currentDraft.version}</span></span><span>{statusLabel(currentDraft.status)}<Icon name="chevron" size={16} /></span></button>}</article>; })}</div>}<div className="rules-note"><Icon name="help" size={18} /><p>食材包装毛利率 =（售价 − 食材包装成本）÷ 售价。未计房租、人工、佣金、补贴与税费。现价达标时无需强行调价，建议不预测销量变化。</p></div>{editing && <CostEditor product={editing} mock={connection?.active_source?.mode === 'MOCK'} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); onRefresh(); }} />}{draft && <DraftEditor key={draft.id} initialDraft={draft} onClose={() => setDraft(null)} onChanged={onRefresh} />}</>;
}
