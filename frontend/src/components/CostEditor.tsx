import { useState, type FormEvent } from 'react';
import { api, errorMessage } from '../api';
import type { Product } from '../types';
import { fenToYuan, parseYuan } from '../lib/money';
import { dateTime } from '../lib/format';
import { Icon } from './Icon';
import { Drawer, ErrorBox } from './UI';

interface Item { key: string; name: string; quantity: string; unitCost: string }
export function CostEditor({ product, mock, onClose, onSaved }: { product: Product; mock: boolean; onClose: () => void; onSaved: () => void }) {
  const input = product.package_input;
  const [name, setName] = useState(input?.package_name ?? product.name);
  const [items, setItems] = useState<Item[]>(input?.contents?.length ? input.contents.map(item => ({ key: crypto.randomUUID(), name: item.name, quantity: String(item.quantity), unitCost: fenToYuan(item.unit_ingredient_cost_fen) })) : [{ key: crypto.randomUUID(), name: '', quantity: '1', unitCost: '' }]);
  const [packaging, setPackaging] = useState(input ? fenToYuan(input.packaging_cost_fen) : '');
  const [price, setPrice] = useState(input ? fenToYuan(input.reference_price_fen) : '');
  const [target, setTarget] = useState(input ? fenToYuan(input.target_margin_bps) : '45.00');
  const [confirmed, setConfirmed] = useState(input?.single_sku_confirmed ?? false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  function updateItem(key: string, field: keyof Item, value: string) { setItems(values => values.map(item => item.key === key ? { ...item, [field]: value } : item)); }
  async function save(event: FormEvent) {
    event.preventDefault(); setError('');
    const packagingFen = parseYuan(packaging), priceFen = parseYuan(price), targetBps = parseYuan(target);
    const contents = items.map(item => ({ name: item.name.trim(), quantity: Number(item.quantity), unit_ingredient_cost_fen: parseYuan(item.unitCost) }));
    if (!name.trim() || !contents.length || items.some(item => !/^\d+$/.test(item.quantity.trim())) || contents.some(item => !item.name || !Number.isSafeInteger(item.quantity) || item.quantity <= 0 || item.unit_ingredient_cost_fen === null) || packagingFen === null || priceFen === null || priceFen <= 0 || targetBps === null || targetBps >= 10000) { setError('请填写完整套餐：数量为正整数、金额最多两位小数且非负、售价大于 0，目标率在 0% 至 100% 之间。'); return; }
    setBusy(true);
    try { await api.saveInput(product.id, { package_name: name.trim(), contents: contents.map(item => ({ ...item, unit_ingredient_cost_fen: item.unit_ingredient_cost_fen! })), packaging_cost_fen: packagingFen, reference_price_fen: priceFen, target_margin_bps: targetBps, single_sku_confirmed: confirmed }); onSaved(); }
    catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }
  return <Drawer title="套餐资料与成本" eyebrow={product.name} onClose={onClose} wide><form className="cost-form" onSubmit={save}><div className="source-callout"><Icon name="receipt" size={20} /><div><strong>{mock ? '演示录入资料 · 非真实门店成本' : '掌柜录入 · 请按本店实际成本确认'}</strong><p>菜品、参考售价和成本由掌柜确认。平台商品资料不提供食材成本。{input?.confirmed_at && ` 上次确认 ${dateTime(input.confirmed_at)}`}</p></div></div><label htmlFor="package-name">套餐名称</label><input id="package-name" value={name} onChange={event => setName(event.target.value)} required maxLength={60} /><div className="form-section-heading"><h3>套餐包含什么</h3><span className="muted small">食材成本按数量 × 单价计算</span></div><div className="cost-items">{items.map((item, index) => <div className="cost-item" key={item.key}><label className="item-name">菜品 / 包含项<input value={item.name} onChange={event => updateItem(item.key, 'name', event.target.value)} placeholder={`如：第 ${index + 1} 项菜品`} required maxLength={60} /></label><label>数量<input inputMode="decimal" value={item.quantity} onChange={event => updateItem(item.key, 'quantity', event.target.value)} required /></label><label>单位食材成本（元）<input inputMode="decimal" value={item.unitCost} onChange={event => updateItem(item.key, 'unitCost', event.target.value)} placeholder="0.00" required /></label><button className="icon-button delete-item" type="button" aria-label={`删除第 ${index + 1} 个包含项`} disabled={items.length === 1} onClick={() => setItems(values => values.filter(value => value.key !== item.key))}><Icon name="trash" size={17} /></button></div>)}</div><button className="text-button add-item" type="button" onClick={() => setItems(values => [...values, { key: crypto.randomUUID(), name: '', quantity: '1', unitCost: '' }])}><Icon name="plus" size={16} />添加一个包含项</button><div className="form-grid"><label>每份包装成本（元）<input inputMode="decimal" value={packaging} onChange={event => setPackaging(event.target.value)} placeholder="0.00" required /></label><label>当前参考售价（元）<input inputMode="decimal" value={price} onChange={event => setPrice(event.target.value)} placeholder="以掌柜确认售价为准" required /></label><label>目标食材包装毛利率（%）<input inputMode="decimal" value={target} onChange={event => setTarget(event.target.value)} placeholder="45.00" required /></label></div><label className="checkbox-label"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} /><span>我已核对这是受支持的普通单 SKU 套餐，以上构成与成本准确。</span></label><div className="subtle-panel small">仅计算食材和包装成本。房租、人工、平台佣金、补贴与税费未计入；该测算不代表净利润。修改资料与成本会使旧草稿确认失效。</div><ErrorBox message={error} /><div className="form-actions"><button className="button button-ghost" type="button" onClick={onClose}>取消</button><button className="button button-primary" disabled={busy}>{busy ? '正在保存…' : '保存资料与成本'}<Icon name="check" size={17} /></button></div></form></Drawer>;
}
