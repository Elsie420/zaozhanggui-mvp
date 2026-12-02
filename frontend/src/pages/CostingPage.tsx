import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ApiError, errorMessage } from '../api';
import { Icon } from '../components/Icon';
import { Drawer } from '../components/UI';
import { dateTime } from '../lib/format';
import { margin, money } from '../lib/money';
import {
  blankCosting, copyCosting, costingApi, costingFromProduct, costingKey, costingPlatforms, costingUnits, draftFromInput,
  exampleCosting, feeBases, feeKinds, newFee, newIngredient, variableCategories, worksheetInput,
  type ChannelCalculation, type CostingCalculation, type CostingDraft, type CostingPlatform, type FeeDraft,
  type IngredientDraft, type VariableCategory, type Worksheet,
} from '../costing';
import type { Product } from '../types';
import '../costing.css';

function Amount({ value, sign = false }: { value?: number | null; sign?: boolean }) {
  return <span className={`cost-amount ${sign && typeof value === 'number' ? value < 0 ? 'cost-loss' : 'cost-gain' : ''}`}>{typeof value === 'number' ? `¥${money(value)}` : '—'}</span>;
}
function NumberInput({ value, onChange, label, placeholder = '待填写', integer = false }: { value: string; onChange: (value: string) => void; label: string; placeholder?: string; integer?: boolean }) {
  return <input type="text" inputMode={integer ? 'numeric' : 'decimal'} aria-label={label} value={value} onChange={event => onChange(event.target.value)} placeholder={placeholder} autoComplete="off" />;
}
function DeleteRow({ onClick, label }: { onClick: () => void; label: string }) {
  return <button type="button" className="cost-icon-button cost-delete" onClick={onClick} title={label} aria-label={label}><Icon name="trash" size={15} /></button>;
}
function SectionHeading({ title, detail, children }: { title: string; detail?: string; children?: ReactNode }) {
  return <div className="cost-section-heading"><div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>{children}</div>;
}

function CostDestination({ calculation, channel }: { calculation: CostingCalculation; channel: ChannelCalculation }) {
  const values = [
    { name: '食材', value: calculation.ingredient_total_fen, className: 'ingredient' },
    { name: '每份其他成本', value: calculation.variable_total_fen, className: 'variable' },
    { name: '渠道扣费', value: channel.fee_total_fen, className: 'channel' },
    { name: '每份固定费用分摊', value: calculation.allocated_overhead_fen, className: 'fixed' },
    { name: '分摊后估算利润', value: channel.estimated_profit_fen, className: 'profit' },
  ];
  const total = Math.max(calculation.merchant_receivable_fen, values.reduce((sum, item) => sum + Math.max(item.value ?? 0, 0), 0), 1);
  return <div className="cost-destination"><div className="cost-destination-heading"><strong>每份收入去向</strong>{channel.estimated_profit_fen !== null && channel.estimated_profit_fen < 0 && <span className="cost-loss">亏损 <Amount value={channel.estimated_profit_fen} /></span>}</div><div className="cost-destination-bar" role="img" aria-label={values.map(item => item.value === null ? `${item.name}待分摊` : `${item.name}${money(item.value)}元`).join('，')}>{values.map(item => item.value !== null && item.value > 0 && <span className={`cost-bar-${item.className}`} key={item.name} style={{ width: `${item.value / total * 100}%` }} title={`${item.name} ¥${money(item.value)}`} />)}</div><div className="cost-destination-key">{values.map(item => <span key={item.name}><i className={`cost-bar-${item.className}`} />{item.name}<b>{item.value === null ? '待分摊' : `¥${money(item.value)}`}</b></span>)}</div></div>;
}

function CostResults({ calculation, platform, stale, pending, error }: { calculation: CostingCalculation | null; platform: CostingPlatform; stale: boolean; pending: boolean; error: string }) {
  const channel = calculation?.channels.find(item => item.platform === platform);
  return <section className={`cost-results ${stale ? 'is-stale' : ''}`} aria-busy={pending}>
    <div className="cost-result-heading"><h2>每份核算</h2><span role="status" className={`cost-preview-status ${stale || error ? 'stale' : ''}`}><i />{pending ? '正在核算…' : error ? '核算未完成' : stale ? '上次结果 · 待更新' : calculation ? '当前输入结果' : '待填写'}</span></div>
    {calculation && channel ? <>
      <div className="cost-equation"><div><span>商家应收</span><Amount value={calculation.merchant_receivable_fen} /></div><b>−</b><div className="cost-channel-number"><span>渠道扣费</span><Amount value={channel.fee_total_fen} /></div><b>=</b><div className="cost-equation-total"><span>扣费后预估金额</span><Amount value={channel.settlement_fen} /></div></div>
      <p className="cost-receipt-detail">顾客实付 ¥{money(calculation.customer_paid_fen)} + 商家实际到账补贴 ¥{money(calculation.merchant_receivable_fen - calculation.customer_paid_fen)}</p>
      <div className="cost-profit-grid"><div><span>产品毛利</span><Amount value={channel.product_gross_profit_fen} sign /><small>毛利率 {margin(channel.product_gross_margin_bps)}</small></div><div><span>扣费后贡献利润</span><Amount value={channel.contribution_profit_fen} sign /><small>贡献利润率 {margin(channel.contribution_margin_bps)}</small></div><div className="cost-estimated"><span>分摊后估算利润</span><Amount value={channel.estimated_profit_fen} sign /><small>估算利润率 {margin(channel.estimated_margin_bps)}</small></div></div>
      <CostDestination calculation={calculation} channel={channel} />
      <dl className="cost-result-detail"><div><dt>食材 + 每份其他成本</dt><dd><Amount value={calculation.direct_cost_fen} /></dd></div><div><dt>本套餐承担的每份固定费用</dt><dd><Amount value={calculation.allocated_overhead_fen} /></dd></div><div><dt>预计月经营结余</dt><dd><Amount value={channel.monthly_estimated_profit_fen} sign /></dd></div></dl>
      <div className="cost-price-line"><div><span>保本售价</span><Amount value={channel.break_even_price_fen} /></div><div><span>目标利润售价</span><Amount value={channel.target_price_fen} /></div><div><span>月保本核销</span><strong>{channel.break_even_volume === null ? '—' : `${channel.break_even_volume.toLocaleString()} 份`}</strong></div></div>
    </> : <div className="cost-result-empty"><Icon name="chart" size={28} /><strong>等待完整核算资料</strong><span>采购价、净用量和出成率</span><span>渠道扣费与本套餐承担的月固定费用</span></div>}
    <p className="cost-accounting-note">利润率以商家应收为分母。分摊后利润与月经营结余是经营估算，非会计净利润；保本价与目标价不预测销量。</p>
  </section>;
}

function PlatformComparison({ calculation, platform, stale, onSelect }: { calculation: CostingCalculation | null; platform: CostingPlatform; stale: boolean; onSelect: (platform: CostingPlatform) => void }) {
  const rows: { label: string; key: keyof ChannelCalculation; percent?: boolean; volume?: boolean; sign?: boolean }[] = [
    { label: '扣费后预估金额 / 份', key: 'settlement_fen' }, { label: '渠道扣费 / 份', key: 'fee_total_fen' },
    { label: '产品毛利 / 份', key: 'product_gross_profit_fen', sign: true }, { label: '扣费后贡献利润 / 份', key: 'contribution_profit_fen', sign: true },
    { label: '分摊后估算利润 / 份', key: 'estimated_profit_fen', sign: true }, { label: '估算利润率', key: 'estimated_margin_bps', percent: true },
    { label: '保本售价', key: 'break_even_price_fen' }, { label: '目标利润售价', key: 'target_price_fen' },
    { label: '月保本核销份数', key: 'break_even_volume', volume: true }, { label: '预计月经营结余', key: 'monthly_estimated_profit_fen', sign: true },
  ];
  return <section className={`cost-comparison ${stale ? 'is-stale' : ''}`}><SectionHeading title="三平台对照" detail="同一套餐成本，分别按各渠道手填费用核算" /><div className="cost-table-scroll"><table className="cost-compare-table"><thead><tr><th scope="col">核算项目</th>{costingPlatforms.map(item => <th scope="col" key={item.id} className={platform === item.id ? 'selected' : ''}><button type="button" onClick={() => onSelect(item.id)} aria-pressed={platform === item.id}>{item.label}{platform === item.id && <Icon name="check" size={13} />}</button></th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.key}><th scope="row">{row.label}</th>{costingPlatforms.map(item => { const channel = calculation?.channels.find(value => value.platform === item.id); const value = channel?.[row.key]; return <td key={item.id} className={platform === item.id ? 'selected' : ''}>{row.percent ? margin(value) : row.volume ? typeof value === 'number' ? `${value.toLocaleString()} 份` : '—' : <Amount value={typeof value === 'number' ? value : null} sign={row.sign} />}</td>; })}</tr>)}</tbody></table></div></section>;
}

type Panel = 'saved' | 'history' | 'products' | 'latest' | null;
type PersistedCosting = { draft: CostingDraft; sheetId: string; record: Worksheet | null };
function costingStorageKey(storeId: string) { return `zzg.costing.draft:${storeId}`; }
function readPersistedCosting(storeId: string): PersistedCosting | null {
  try {
    const raw = sessionStorage.getItem(costingStorageKey(storeId));
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<PersistedCosting>;
    if (!value || typeof value !== 'object' || typeof value.sheetId !== 'string' || !value.draft || typeof value.draft !== 'object') return null;
    if (!Array.isArray(value.draft.ingredients) || !Array.isArray(value.draft.variable_costs) || !Array.isArray(value.draft.overheads) || !Array.isArray(value.draft.channels)) return null;
    return { draft: value.draft as CostingDraft, sheetId: value.sheetId, record: value.record ?? null };
  } catch { return null; }
}
function clearPersistedCosting(storeId: string) {
  try { sessionStorage.removeItem(costingStorageKey(storeId)); } catch { /* Storage may be unavailable. */ }
}
export function CostingPage({ products, storeId }: { products: Product[]; storeId: string }) {
  const restored = useRef(readPersistedCosting(storeId)).current;
  const [draft, setDraft] = useState<CostingDraft>(() => restored?.draft ?? exampleCosting());
  const [sheetId, setSheetId] = useState<string>(() => restored?.sheetId ?? crypto.randomUUID());
  const [record, setRecord] = useState<Worksheet | null>(() => restored?.record ?? null);
  const [historical, setHistorical] = useState(false);
  const [worksheets, setWorksheets] = useState<Worksheet[]>([]);
  const [versions, setVersions] = useState<Worksheet[]>([]);
  const [panel, setPanel] = useState<Panel>(null);
  const [panelLoading, setPanelLoading] = useState(false);
  const [latest, setLatest] = useState<Worksheet | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState(() => restored ? '已恢复本浏览器未保存编辑。' : '');
  const [listError, setListError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [touched, setTouched] = useState(() => !!restored);
  const [discardAction, setDiscardAction] = useState<{ action: () => void; label: string } | null>(null);
  const [preview, setPreview] = useState<{ key: string; calculation: CostingCalculation } | null>(null);
  const [previewError, setPreviewError] = useState('');
  const [calculating, setCalculating] = useState(false);
  const [retry, setRetry] = useState(0);
  const sequence = useRef(0);
  const session = useRef(0);
  const panelRequest = useRef(0);
  const compiled = useMemo(() => worksheetInput(draft), [draft]);
  const inputKey = compiled.input ? costingKey(compiled.input) : '';
  const currentKey = useRef(inputKey);
  currentKey.current = inputKey;
  const savedSame = !!record && !!inputKey && inputKey === costingKey(record.data);
  const dirty = !!record ? !savedSame : touched;
  const calculation = historical && record ? record.calculation : preview?.key === inputKey ? preview.calculation : (savedSame ? record?.calculation ?? null : null);
  const stale = !historical && (!inputKey || (preview?.key !== inputKey && !savedSame));
  const selectedChannel = draft.channels.find(item => item.platform === draft.selected_platform)!;
  const activeWarnings = !stale ? calculation?.warnings ?? [] : [];
  const relevantBlocking = record?.calculation.warnings.some(item => item.blocking && (!item.platform || item.platform === record.data.selected_platform));
  const canConfirm = !!record && savedSame && !historical && record.status !== 'confirmed' && record.data.data_source === 'merchant' && record.data.costs_reviewed && !!record.data.channels.find(item => item.platform === record.data.selected_platform)?.rates_reviewed && !relevantBlocking;

  useEffect(() => {
    const controller = new AbortController();
    void costingApi.list(controller.signal).then(setWorksheets).catch(reason => { if (!controller.signal.aborted) setListError(errorMessage(reason)); });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const requestSequence = ++sequence.current;
    const controller = new AbortController();
    setPreviewError('');
    if (!compiled.input || historical) { setCalculating(false); return () => controller.abort(); }
    setCalculating(true);
    const timer = window.setTimeout(() => {
      void costingApi.preview(compiled.input!, controller.signal).then(value => {
        if (requestSequence === sequence.current && !controller.signal.aborted) setPreview({ key: inputKey, calculation: value });
      }).catch(reason => {
        if (requestSequence === sequence.current && !controller.signal.aborted) setPreviewError(errorMessage(reason));
      }).finally(() => { if (requestSequence === sequence.current && !controller.signal.aborted) setCalculating(false); });
    }, 350);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [inputKey, historical, retry]);

  useEffect(() => {
    if (!dirty || historical) {
      clearPersistedCosting(storeId);
      return;
    }
    try { sessionStorage.setItem(costingStorageKey(storeId), JSON.stringify({ draft, sheetId, record } satisfies PersistedCosting)); } catch { /* A full or disabled session store should not block editing. */ }
  }, [dirty, historical, draft, sheetId, record, storeId]);

  useEffect(() => {
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty || historical) return;
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [dirty, historical]);

  function edit(update: (value: CostingDraft) => CostingDraft, reviewCosts = true) {
    setDraft(value => { const next = update(value); return reviewCosts ? { ...next, costs_reviewed: false } : next; });
    setTouched(true); setNotice(''); setError('');
  }
  function editIngredient(id: string, key: keyof IngredientDraft, value: string) {
    edit(previous => ({ ...previous, ingredients: previous.ingredients.map(row => row.id === id ? { ...row, [key]: value } : row) }));
  }
  function editFee(id: string, key: keyof FeeDraft, value: string) {
    edit(previous => ({ ...previous, channels: previous.channels.map(channel => channel.platform === previous.selected_platform ? { ...channel, rates_reviewed: false, fees: channel.fees.map(row => row.id === id ? { ...row, [key]: value } : row) } : channel) }), false);
  }
  function selectPlatform(platform: CostingPlatform) { if (!historical) edit(value => ({ ...value, selected_platform: platform }), false); }
  function replace(action: () => void, label: string) {
    if (dirty && touched) setDiscardAction({ action, label }); else action();
  }
  function reset(next: CostingDraft) {
    session.current += 1; panelRequest.current += 1; clearPersistedCosting(storeId); setDraft(next); setSheetId(crypto.randomUUID()); setRecord(null); setHistorical(false); setTouched(false); setPreview(null); setConflict(false); setError(''); setNotice(''); setPanel(null);
  }
  function adopt(value: Worksheet, fromHistory = false) {
    session.current += 1; panelRequest.current += 1; clearPersistedCosting(storeId); setDraft(draftFromInput(value.data)); setSheetId(value.id); setRecord(value); setHistorical(fromHistory); setTouched(false); setPreview({ key: costingKey(value.data), calculation: value.calculation }); setConflict(false); setError(''); setNotice(''); setPanel(null);
  }
  function remember(value: Worksheet) { setWorksheets(values => [value, ...values.filter(item => item.id !== value.id)].sort((a, b) => b.updated_at.localeCompare(a.updated_at))); }
  async function save() {
    if (!compiled.input || busy || historical) { if (compiled.error) setError(compiled.error); return; }
    const snapshot = compiled.input, key = inputKey, activeSession = session.current;
    setBusy('save'); setError(''); setNotice('');
    try {
      const value = await costingApi.save(sheetId, record?.version ?? 0, snapshot);
      remember(value);
      if (activeSession === session.current) {
        setRecord(value); setConflict(false);
        if (currentKey.current === key) { clearPersistedCosting(storeId); setTouched(false); setPreview({ key, calculation: value.calculation }); }
        setNotice(`已保存 v${value.version}${currentKey.current === key ? '' : '；保存期间的新编辑尚未保存'}。`);
      }
    } catch (reason) { if (activeSession === session.current) { setError(errorMessage(reason)); if (reason instanceof ApiError && reason.status === 409) setConflict(true); } }
    finally { setBusy(''); }
  }
  async function confirm() {
    if (!canConfirm || !record || busy) return;
    const activeSession = session.current;
    const activeSheetId = record.id;
    setBusy('confirm'); setError(''); setNotice('');
    try {
      const value = await costingApi.confirm(record);
      if (activeSession === session.current && sheetId === activeSheetId) {
        setRecord(value); remember(value);
        if (currentKey.current === costingKey(value.data)) clearPersistedCosting(storeId);
        setNotice(currentKey.current === costingKey(value.data) ? `v${value.version} 已由本店核对确认。` : `v${value.version} 已确认；确认期间的新编辑尚未保存。`);
      }
    }
    catch (reason) { setError(errorMessage(reason)); if (reason instanceof ApiError && reason.status === 409) setConflict(true); }
    finally { setBusy(''); }
  }
  async function exportSaved(value: Worksheet) {
    if (busy) return;
    setBusy(`export-${value.version}`); setError('');
    try {
      const file = await costingApi.export(value.id, value.version);
      const url = URL.createObjectURL(new Blob([file.content], { type: 'text/csv;charset=utf-8' }));
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = file.filename; document.body.append(anchor); anchor.click(); anchor.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice(`已导出已保存的 v${value.version}。`);
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(''); }
  }
  async function openHistory() {
    if (!record) return;
    const targetId = record.id;
    const targetSession = session.current;
    const requestId = ++panelRequest.current;
    setPanel('history'); setPanelLoading(true); setError('');
    try {
      const value = await costingApi.versions(targetId);
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setVersions(value);
    } catch (reason) {
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setError(errorMessage(reason));
    } finally {
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setPanelLoading(false);
    }
  }
  async function openLatest() {
    const targetId = sheetId;
    const targetSession = session.current;
    const requestId = ++panelRequest.current;
    setPanel('latest'); setPanelLoading(true); setLatest(null);
    try {
      const value = await costingApi.get(targetId);
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setLatest(value);
    } catch (reason) {
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setError(errorMessage(reason));
    } finally {
      if (requestId === panelRequest.current && targetSession === session.current && sheetId === targetId) setPanelLoading(false);
    }
  }
  function copyCurrent() { const next = copyCosting(draft); reset(next); setTouched(true); setNotice('已复制为本店未确认核算，请按本店实际情况修改并核对成本和费率。'); }
  const ingredientCosts = new Map(calculation?.ingredient_lines.map(row => [row.id, row.cost_fen]) ?? []);
  const feeLines = new Map(calculation?.channels.find(channel => channel.platform === draft.selected_platform)?.fee_lines.map(row => [row.id, row]) ?? []);

  return <div className="costing-page">
    <header className="cost-page-heading"><div><h1>套餐成本核算</h1><p>从每份用料，算到各渠道扣费与利润预估</p></div><button type="button" className="cost-button" onClick={() => setPanel('saved')} disabled={!!busy}><Icon name="receipt" size={16} />本店核算<span className="cost-count">{worksheets.length}</span></button></header>
    <div className="cost-toolbar"><div className="cost-toolbar-start"><button type="button" className="cost-button" disabled={!!busy} onClick={() => replace(() => reset(blankCosting()), '新建空白核算')}><Icon name="plus" size={15} />新建空白</button><button type="button" className="cost-button cost-button-quiet" disabled={!!busy} onClick={() => replace(() => reset(exampleCosting()), '载入演示套餐')}>演示双人套餐</button><button type="button" className="cost-button cost-button-quiet" disabled={!!busy} onClick={() => setPanel('products')}><Icon name="package" size={15} />引用平台套餐</button></div><div className="cost-toolbar-end"><button type="button" className="cost-icon-button" title="查看历史版本" aria-label="查看历史版本" disabled={!record || !!busy} onClick={() => void openHistory()}><Icon name="clock" size={17} /></button><button type="button" className="cost-icon-button" title={savedSame && record ? `导出已保存 v${record.version} CSV` : '保存当前核算后导出 CSV'} aria-label="导出已保存版本 CSV" disabled={!record || !savedSame || !!busy} onClick={() => record && void exportSaved(record)}><Icon name="download" size={17} /></button><button type="button" className="cost-button" disabled={!!busy} onClick={() => replace(copyCurrent, '复制当前核算')}>复制{draft.data_source === 'example' ? '为本店核算' : '核算'}</button><button type="button" className="cost-button cost-button-primary" disabled={!compiled.input || historical || !!busy} onClick={() => void save()}><Icon name="check" size={15} />{busy === 'save' ? '保存中…' : record ? '保存新版本' : '保存核算'}</button></div></div>
    <div className={`cost-source-line ${draft.data_source === 'example' ? 'is-example' : ''}`}><div><Icon name={draft.data_source === 'example' ? 'help' : 'shield'} size={16} /><strong>{draft.data_source === 'example' ? '演示数据 · 非本店真实成本与平台费率' : '本店手填核算'}</strong><span>{historical && record ? `历史快照 v${record.version} · 只读` : record ? `${savedSame ? '已保存' : '有未保存更改'} · v${record.version}${record.status === 'confirmed' && savedSame ? ' · 已确认' : ' · 待确认'}` : '尚未保存'}</span></div>{draft.data_source === 'example' && <span>示例不可确认</span>}{historical && <button type="button" className="cost-text-button" disabled={!!busy} onClick={() => void openLatest()}>读取最新版<Icon name="arrow" size={13} /></button>}</div>
    {listError && <div className="cost-message cost-message-error" role="alert">历史列表读取失败：{listError}<button type="button" className="cost-text-button" onClick={() => { setListError(''); void costingApi.list().then(setWorksheets).catch(reason => setListError(errorMessage(reason))); }}>重试</button></div>}
    {error && <div className="cost-message cost-message-error" role="alert"><Icon name="help" size={16} /><span>{error}</span></div>}
    {conflict && <div className="cost-message cost-conflict"><span>服务器版本已变化，本地编辑已保留。</span><button type="button" className="cost-text-button" disabled={!!busy} onClick={() => void openLatest()}>查看最新版<Icon name="arrow" size={14} /></button><button type="button" className="cost-text-button" disabled={!!busy} onClick={copyCurrent}>复制本地编辑为新核算</button></div>}
    {notice && <div className="cost-message cost-message-success" role="status"><Icon name="check" size={15} /><span>{notice}</span></div>}
    <div className="cost-workspace">
      <fieldset className="cost-editor" disabled={historical}>
        <section className="cost-section cost-basics"><div className="cost-identity"><label>套餐名称<input value={draft.name} maxLength={100} placeholder="例如：本店招牌双人套餐" onChange={event => edit(value => ({ ...value, name: event.target.value }), false)} /></label><label>备注<input value={draft.note} maxLength={2000} placeholder="采购时间、适用门店或活动条件" onChange={event => edit(value => ({ ...value, note: event.target.value }), false)} /></label></div><div className="cost-basic-grid"><label>套餐售价 / 元<NumberInput label="套餐售价（元）" value={draft.sale_price} onChange={sale_price => edit(value => ({ ...value, sale_price }), false)} /></label><label>商家承担优惠 / 元<NumberInput label="商家承担优惠（元）" value={draft.merchant_discount} onChange={merchant_discount => edit(value => ({ ...value, merchant_discount }), false)} /></label><label>实际到账补贴 / 元<NumberInput label="商家实际到账补贴（元）" value={draft.platform_subsidy} onChange={platform_subsidy => edit(value => ({ ...value, platform_subsidy }), false)} /></label><label>目标利润率 / %<NumberInput label="目标利润率（百分比）" value={draft.target_margin} onChange={target_margin => edit(value => ({ ...value, target_margin }), false)} /></label></div><p className="cost-field-note">商家应收 = 售价 − 商家承担优惠 + 实际到账补贴。补贴仅填额外支付给商家的金额。</p></section>
        <section className="cost-section"><SectionHeading title="食材与出成损耗" detail="按每份套餐的净用量核算；采购耗用 = 净用量 ÷ 出成率"><button type="button" className="cost-text-button" disabled={draft.ingredients.length >= 100} onClick={() => edit(value => ({ ...value, ingredients: [...value.ingredients, newIngredient()] }))}><Icon name="plus" size={14} />添加食材</button></SectionHeading><div className="cost-table-scroll"><table className="cost-edit-table cost-ingredient-table"><thead><tr><th>所属菜品</th><th>食材名称</th><th>采购价 / 元</th><th>采购数量 · 单位</th><th>每份净用量 · 单位</th><th>出成率 / %</th><th>每份成本</th><th><span className="cost-sr-only">操作</span></th></tr></thead><tbody>{draft.ingredients.map((row, index) => <tr key={row.id}><td data-label="所属菜品"><input aria-label={`食材 ${index + 1} 所属菜品`} value={row.dish} maxLength={100} placeholder="可选" onChange={event => editIngredient(row.id, 'dish', event.target.value)} /></td><td data-label="食材名称"><input aria-label={`食材 ${index + 1} 名称`} value={row.name} maxLength={100} placeholder="食材名称" onChange={event => editIngredient(row.id, 'name', event.target.value)} /></td><td data-label="采购价 / 元"><NumberInput label={`食材 ${index + 1} 采购价（元）`} value={row.purchase_price} onChange={value => editIngredient(row.id, 'purchase_price', value)} /></td><td data-label="采购数量 · 单位"><div className="cost-input-pair"><NumberInput label={`食材 ${index + 1} 采购数量`} value={row.purchase_quantity} onChange={value => editIngredient(row.id, 'purchase_quantity', value)} /><select aria-label={`食材 ${index + 1} 采购单位`} value={row.purchase_unit} onChange={event => editIngredient(row.id, 'purchase_unit', event.target.value)}>{costingUnits.map(unit => <option key={unit.id} value={unit.id}>{unit.label}</option>)}</select></div></td><td data-label="每份净用量 · 单位"><div className="cost-input-pair"><NumberInput label={`食材 ${index + 1} 每份净用量`} value={row.usage_quantity} onChange={value => editIngredient(row.id, 'usage_quantity', value)} /><select aria-label={`食材 ${index + 1} 用量单位`} value={row.usage_unit} onChange={event => editIngredient(row.id, 'usage_unit', event.target.value)}>{costingUnits.map(unit => <option key={unit.id} value={unit.id}>{unit.label}</option>)}</select></div></td><td data-label="出成率 / %"><NumberInput label={`食材 ${index + 1} 出成率（百分比）`} value={row.yield_percent} onChange={value => editIngredient(row.id, 'yield_percent', value)} /></td><td data-label="每份成本" className={stale ? 'cost-line-stale' : ''}><Amount value={ingredientCosts.get(row.id)} /></td><td className="cost-row-action"><DeleteRow label={`删除食材 ${index + 1}`} onClick={() => edit(value => ({ ...value, ingredients: value.ingredients.filter(item => item.id !== row.id) }))} /></td></tr>)}</tbody></table></div>{!draft.ingredients.length && <div className="cost-empty-line">尚未列食材成本<button type="button" className="cost-text-button" onClick={() => edit(value => ({ ...value, ingredients: [newIngredient()] }))}><Icon name="plus" size={14} />添加食材</button></div>}</section>
        <section className="cost-section"><SectionHeading title="每份其他成本" detail="按份计的包材、调味、计件人工和能源"><button type="button" className="cost-text-button" disabled={draft.variable_costs.length >= 30} onClick={() => edit(value => ({ ...value, variable_costs: [...value.variable_costs, { id: crypto.randomUUID(), name: '', category: 'other', amount: '' }] }))}><Icon name="plus" size={14} />添加成本</button></SectionHeading><div className="cost-variable-rows">{draft.variable_costs.map((row, index) => <div className="cost-variable-row" key={row.id}><select aria-label={`每份成本 ${index + 1} 类别`} value={row.category} onChange={event => edit(value => ({ ...value, variable_costs: value.variable_costs.map(item => item.id === row.id ? { ...item, category: event.target.value as VariableCategory } : item) }))}>{variableCategories.map(category => <option key={category.id} value={category.id}>{category.label}</option>)}</select><input value={row.name} maxLength={100} aria-label={`每份成本 ${index + 1} 名称`} placeholder="成本名称" onChange={event => edit(value => ({ ...value, variable_costs: value.variable_costs.map(item => item.id === row.id ? { ...item, name: event.target.value } : item) }))} /><div className="cost-unit-input"><NumberInput label={`每份成本 ${index + 1} 金额（元）`} value={row.amount} onChange={amount => edit(value => ({ ...value, variable_costs: value.variable_costs.map(item => item.id === row.id ? { ...item, amount } : item) }))} /><span>元 / 份</span></div><DeleteRow label={`删除每份成本 ${index + 1}`} onClick={() => edit(value => ({ ...value, variable_costs: value.variable_costs.filter(item => item.id !== row.id) }))} /></div>)}</div>{!draft.variable_costs.length && <p className="cost-empty-line">未列每份其他成本</p>}</section>
        <section className="cost-section"><SectionHeading title="本套餐承担的月固定费用" detail="填入本核算单分配到本套餐的房租、固定人工等；不要与每份人工、能源重复计算"><button type="button" className="cost-text-button" disabled={draft.overheads.length >= 30} onClick={() => edit(value => ({ ...value, overheads: [...value.overheads, { id: crypto.randomUUID(), name: '', monthly_cost: '' }] }))}><Icon name="plus" size={14} />添加月费用</button></SectionHeading><div className="cost-overhead-content"><div className="cost-overhead-rows">{draft.overheads.map((row, index) => <div className="cost-overhead-row" key={row.id}><input aria-label={`本套餐承担的月固定费用 ${index + 1} 名称`} value={row.name} maxLength={100} placeholder="如：本套餐分配房租" onChange={event => edit(value => ({ ...value, overheads: value.overheads.map(item => item.id === row.id ? { ...item, name: event.target.value } : item) }))} /><div className="cost-unit-input"><NumberInput label={`本套餐承担的月固定费用 ${index + 1} 金额（元）`} value={row.monthly_cost} onChange={monthly_cost => edit(value => ({ ...value, overheads: value.overheads.map(item => item.id === row.id ? { ...item, monthly_cost } : item) }))} /><span>元 / 月</span></div><DeleteRow label={`删除本套餐承担的月固定费用 ${index + 1}`} onClick={() => edit(value => ({ ...value, overheads: value.overheads.filter(item => item.id !== row.id) }))} /></div>)}{!draft.overheads.length && <p className="cost-empty-line">未列本套餐承担的月固定费用</p>}</div><label className="cost-volume-field">本套餐预计月核销量<NumberInput label="本套餐预计月核销量" value={draft.monthly_volume} integer placeholder="未确定可留空" onChange={monthly_volume => edit(value => ({ ...value, monthly_volume }))} /><small>每份承担 <Amount value={calculation?.allocated_overhead_fen} /></small></label></div><p className="cost-field-note">月固定费用是从门店总固定费用分配到本套餐的份额，系统不会在不同核算单之间自动分配；已列入每份成本的人工或能源不要再次填入。</p><label className="cost-review"><input type="checkbox" checked={draft.costs_reviewed} disabled={draft.data_source === 'example'} onChange={event => edit(value => ({ ...value, costs_reviewed: event.target.checked }), false)} /><span>已按本店实际情况核对食材、出成率、每份成本与本套餐承担的月固定费用</span></label></section>
        <section className="cost-section cost-channel-section"><SectionHeading title="渠道扣费与预估" detail="各平台独立手填；费率 × 计费基数 + 每份固定费，结果不是平台账单" /><div className="cost-platform-tabs" role="tablist" aria-label="渠道费用平台">{costingPlatforms.map(item => <button type="button" role="tab" aria-selected={draft.selected_platform === item.id} key={item.id} className={draft.selected_platform === item.id ? 'active' : ''} onClick={() => selectPlatform(item.id)}>{item.short}<span>{draft.channels.find(channel => channel.platform === item.id)?.rates_reviewed ? '已核对' : '待核对'}</span></button>)}</div><div className="cost-table-scroll"><table className="cost-edit-table cost-fee-table"><thead><tr><th>费用名称</th><th>类型</th><th>费率 / %</th><th>计费基数</th><th>固定费 / 元每份</th><th>本次扣费</th><th><span className="cost-sr-only">操作</span></th></tr></thead><tbody>{selectedChannel.fees.map((row, index) => <tr key={row.id}><td data-label="费用名称"><input aria-label={`渠道费 ${index + 1} 名称`} value={row.name} maxLength={100} placeholder="费用名称" onChange={event => editFee(row.id, 'name', event.target.value)} /></td><td data-label="类型"><select aria-label={`渠道费 ${index + 1} 类型`} value={row.kind} onChange={event => editFee(row.id, 'kind', event.target.value)}>{feeKinds.map(kind => <option key={kind.id} value={kind.id}>{kind.label}</option>)}</select></td><td data-label="费率 / %"><NumberInput label={`渠道费 ${index + 1} 费率（百分比）`} value={row.rate} onChange={value => editFee(row.id, 'rate', value)} /></td><td data-label="计费基数"><select aria-label={`渠道费 ${index + 1} 计费基数`} value={row.basis} onChange={event => editFee(row.id, 'basis', event.target.value)}>{feeBases.map(basis => <option key={basis.id} value={basis.id}>{basis.label}</option>)}</select>{feeLines.has(row.id) && <small className="cost-basis-value">基数 ¥{money(feeLines.get(row.id)!.basis_fen)}</small>}</td><td data-label="固定费 / 元每份"><NumberInput label={`渠道费 ${index + 1} 每份固定费（元）`} value={row.fixed} onChange={value => editFee(row.id, 'fixed', value)} /></td><td data-label="本次扣费" className={stale ? 'cost-line-stale' : ''}><Amount value={feeLines.get(row.id)?.amount_fen} /></td><td className="cost-row-action"><DeleteRow label={`删除渠道费 ${index + 1}`} onClick={() => edit(value => ({ ...value, channels: value.channels.map(channel => channel.platform === value.selected_platform ? { ...channel, rates_reviewed: false, fees: channel.fees.filter(item => item.id !== row.id) } : channel) }), false)} /></td></tr>)}</tbody></table></div>{!selectedChannel.fees.length && <p className="cost-empty-line">此渠道未列扣费项目，当前按零扣费核算，需本店核对。</p>}<div className="cost-channel-footer"><button type="button" className="cost-text-button" disabled={selectedChannel.fees.length >= 12} onClick={() => edit(value => ({ ...value, channels: value.channels.map(channel => channel.platform === value.selected_platform ? { ...channel, rates_reviewed: false, fees: [...channel.fees, newFee()] } : channel) }), false)}><Icon name="plus" size={14} />添加渠道费用</button><label className="cost-review"><input type="checkbox" checked={selectedChannel.rates_reviewed} disabled={draft.data_source === 'example'} onChange={event => edit(value => ({ ...value, channels: value.channels.map(channel => channel.platform === value.selected_platform ? { ...channel, rates_reviewed: event.target.checked } : channel) }), false)} /><span>已核对本渠道全部费率、计费基数与固定费</span></label></div></section>
      </fieldset>
      <aside className="cost-summary"><div className="cost-summary-platform">{costingPlatforms.find(item => item.id === draft.selected_platform)?.label}<span>{draft.data_source === 'example' ? '演示核算' : '本店核算'}</span></div><CostResults calculation={calculation} platform={draft.selected_platform} stale={stale} pending={calculating} error={previewError} />{(compiled.error || previewError) && <div className="cost-preview-error" role="status"><Icon name="help" size={15} /><span>{compiled.error || previewError}</span>{previewError && <button type="button" className="cost-text-button" onClick={() => setRetry(value => value + 1)}>重试</button>}</div>}{activeWarnings.length > 0 && <div className="cost-warnings">{activeWarnings.filter(item => !item.platform || item.platform === draft.selected_platform).map((item, index) => <p key={`${item.code}-${index}`} className={item.blocking ? 'blocking' : ''}><Icon name={item.blocking ? 'help' : 'receipt'} size={13} /><span>{item.message}</span></p>)}</div>}<div className="cost-confirm-area"><div><strong>{historical ? '历史版本只读' : record?.status === 'confirmed' && savedSame ? `v${record.version} 已由本店确认` : savedSame ? `v${record?.version} 等待本店确认` : '当前编辑尚未保存'}</strong><p>{draft.data_source === 'example' ? '请复制为本店核算后核对实际成本与费率。' : '确认表示本店已核对输入，不代表平台已对账。'}</p></div><button type="button" className="cost-button cost-button-primary" disabled={!canConfirm || !!busy} onClick={() => void confirm()}><Icon name="shield" size={15} />{busy === 'confirm' ? '确认中…' : '确认已核对版本'}</button></div></aside>
    </div>
    <PlatformComparison calculation={calculation} platform={draft.selected_platform} stale={stale} onSelect={selectPlatform} />
    <footer className="cost-footer"><span>{record ? `已保存版本 v${record.version} · ${dateTime(record.updated_at)}` : '未保存核算'}{historical ? ' · 历史快照' : ''}</span><span>{calculation ? `核算规则 ${calculation.rule_version}` : '金额以人民币元展示'}</span></footer>

    {!discardAction && panel === 'saved' && <Drawer title="本店已保存核算" eyebrow="成本工作台" onClose={() => setPanel(null)} wide><div className="cost-drawer-content">{listError && <p className="cost-message cost-message-error">{listError}</p>}{!worksheets.length ? <div className="cost-drawer-empty">暂无已保存核算</div> : worksheets.map(item => <div className="cost-saved-row" key={item.id}><div><strong>{item.data.name}</strong><span>{item.data.data_source === 'example' ? '演示数据' : '本店核算'} · v{item.version} · {item.status === 'confirmed' ? '已确认' : '待确认'}</span><small>{dateTime(item.updated_at)}</small></div><Amount value={item.data.sale_price_fen} /><button type="button" className="cost-button" onClick={() => replace(() => adopt(item), `载入「${item.data.name}」`)}>载入<Icon name="arrow" size={14} /></button></div>)}</div></Drawer>}
    {!discardAction && panel === 'history' && <Drawer title="已保存版本" eyebrow={record?.data.name} onClose={() => setPanel(null)} wide><div className="cost-drawer-content">{panelLoading ? <div className="cost-drawer-empty">正在读取版本…</div> : !versions.length ? <div className="cost-drawer-empty">暂无可载入的历史版本</div> : versions.map((item, index) => <div className="cost-saved-row" key={`${item.id}-${item.version}`}><div><strong>v{item.version} · {item.data.name}</strong><span>{item.data.data_source === 'example' ? '演示数据' : '本店核算'} · {item.status === 'confirmed' ? '已确认' : '待确认'}{index === 0 ? ' · 最新保存版本' : ' · 历史快照'}</span><small>{dateTime(item.updated_at)}</small></div><button type="button" className="cost-icon-button" title={`导出 v${item.version} CSV`} aria-label={`导出 v${item.version} CSV`} disabled={!!busy} onClick={() => void exportSaved(item)}><Icon name="download" size={17} /></button><button type="button" className="cost-button" onClick={() => replace(() => adopt(item, index !== 0), `查看 v${item.version}`)}>查看<Icon name="arrow" size={14} /></button></div>)}</div></Drawer>}
    {!discardAction && panel === 'products' && <Drawer title="引用平台套餐成本" eyebrow="仅引用已录入资料" onClose={() => setPanel(null)} wide><div className="cost-drawer-content"><p className="cost-drawer-note">仅引用已录入的每份成本；采购价、损耗和渠道费用仍需核对。平台没有提供的成本不会自动补齐。</p>{!products.length ? <div className="cost-drawer-empty">当前没有可引用的平台套餐</div> : products.map(item => <div className="cost-saved-row" key={item.id}><div><strong>{item.name}</strong><span>{costingPlatforms.find(platform => platform.id === item.platform)?.label ?? '平台商品'} · {item.package_input ? item.mode === 'MOCK' ? '已录示例成本' : '已有成本资料' : '未录成本，暂不可引用'}</span></div><button type="button" className="cost-button" disabled={!item.package_input} onClick={() => replace(() => { const imported = costingFromProduct(item); if (imported) { reset(imported); setTouched(true); } }, `引用「${item.name}」`)}>引用<Icon name="arrow" size={14} /></button></div>)}</div></Drawer>}
    {!discardAction && panel === 'latest' && <Drawer title="服务器最新版本" eyebrow="本地编辑仍保留" onClose={() => setPanel(null)}><div className="cost-drawer-content">{panelLoading ? <div className="cost-drawer-empty">正在读取最新版…</div> : latest ? <><div className="cost-latest-summary"><strong>{latest.data.name}</strong><span>v{latest.version} · {latest.status === 'confirmed' ? '已确认' : '待确认'} · {dateTime(latest.updated_at)}</span><dl><div><dt>套餐售价</dt><dd><Amount value={latest.data.sale_price_fen} /></dd></div><div><dt>每份直接成本</dt><dd><Amount value={latest.calculation.direct_cost_fen} /></dd></div></dl></div><button type="button" className="cost-button cost-button-primary" onClick={() => replace(() => adopt(latest), '以最新版替换本地编辑')}>载入这个版本<Icon name="arrow" size={15} /></button></> : <p className="cost-message cost-message-error">{error || '暂时无法读取最新版本。'}</p>}</div></Drawer>}
    {discardAction && <Drawer title="当前编辑尚未保存" onClose={() => setDiscardAction(null)}><div className="cost-drawer-content"><p className="cost-drawer-note">继续后将放弃本地未保存更改，并{discardAction.label}。</p><div className="cost-discard-actions"><button type="button" className="cost-button" onClick={() => setDiscardAction(null)}>继续编辑</button><button type="button" className="cost-button cost-button-primary" onClick={() => { const action = discardAction.action; setDiscardAction(null); action(); }}>放弃更改并继续</button></div></div></Drawer>}
  </div>;
}
