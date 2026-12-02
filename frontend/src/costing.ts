import { request } from './api';
import { fenToYuan, parseYuan } from './lib/money';
import type { Product } from './types';

export type CostingPlatform = 'DOUYIN_LIFE' | 'MEITUAN_CATERING' | 'TAOBAO_SHANGOU_INSTORE';
export type FeeBasis = 'sale_price' | 'customer_paid' | 'merchant_receivable';
export type FeeKind = 'platform' | 'influencer' | 'payment' | 'tax' | 'other';
export type VariableCategory = 'packaging' | 'seasoning' | 'labor' | 'energy' | 'other';
export interface IngredientInput { id: string; dish: string; name: string; purchase_price_fen: number; purchase_quantity: string; purchase_unit: string; usage_quantity: string; usage_unit: string; yield_bps: number }
export interface VariableInput { id: string; name: string; category: VariableCategory; amount_fen: number }
export interface OverheadInput { id: string; name: string; monthly_cost_fen: number }
export interface CostingFee { id: string; name: string; kind: FeeKind; rate_bps: number; fixed_fen: number; basis: FeeBasis }
export interface CostingChannel { platform: CostingPlatform; rates_reviewed: boolean; fees: CostingFee[] }
export interface WorksheetInput {
  name: string; note: string; data_source: 'merchant' | 'example'; selected_platform: CostingPlatform;
  sale_price_fen: number; merchant_discount_fen: number; platform_subsidy_fen: number;
  target_margin_bps: number; monthly_volume: number | null; costs_reviewed: boolean;
  ingredients: IngredientInput[]; variable_costs: VariableInput[]; overheads: OverheadInput[]; channels: CostingChannel[];
}
export interface ChannelCalculation {
  platform: CostingPlatform; fee_lines: { id: string; basis_fen: number; amount_fen: number }[];
  fee_total_fen: number; settlement_fen: number; product_gross_profit_fen: number; product_gross_margin_bps: number | null;
  contribution_profit_fen: number; contribution_margin_bps: number | null;
  estimated_profit_fen: number | null; estimated_margin_bps: number | null; monthly_estimated_profit_fen: number | null;
  break_even_price_fen: number | null; target_price_fen: number | null; break_even_volume: number | null;
}
export interface CostingCalculation {
  rule_version: string; customer_paid_fen: number; merchant_receivable_fen: number;
  ingredient_total_fen: number; variable_total_fen: number; direct_cost_fen: number;
  monthly_overhead_fen: number; allocated_overhead_fen: number | null;
  ingredient_lines: { id: string; cost_fen: number }[]; channels: ChannelCalculation[];
  warnings: { code: string; message: string; blocking: boolean; platform?: CostingPlatform }[];
}
export interface Worksheet {
  id: string; version: number; status: 'draft' | 'confirmed'; content_hash: string; data: WorksheetInput; calculation: CostingCalculation;
  created_at: string; updated_at: string; confirmed_at: string | null;
}

const prefix = '/costing';
const encoded = encodeURIComponent;
export const costingApi = {
  preview: (data: WorksheetInput, signal?: AbortSignal) => request<CostingCalculation>(`${prefix}/preview`, { method: 'POST', body: data, signal }),
  list: (signal?: AbortSignal) => request<Worksheet[]>(`${prefix}/worksheets`, { signal }),
  get: (id: string, signal?: AbortSignal) => request<Worksheet>(`${prefix}/worksheets/${encoded(id)}`, { signal }),
  save: (id: string, expected_version: number, data: WorksheetInput) => request<Worksheet>(`${prefix}/worksheets/${encoded(id)}`, { method: 'PUT', body: { expected_version, data } }),
  confirm: (worksheet: Worksheet) => request<Worksheet>(`${prefix}/worksheets/${encoded(worksheet.id)}/confirm`, { method: 'POST', body: { expected_version: worksheet.version, content_hash: worksheet.content_hash } }),
  versions: (id: string, signal?: AbortSignal) => request<Worksheet[]>(`${prefix}/worksheets/${encoded(id)}/versions`, { signal }),
  export: (id: string, version: number) => request<{ filename: string; content: string }>(`${prefix}/worksheets/${encoded(id)}/export?version=${version}`),
};

export const costingPlatforms: { id: CostingPlatform; label: string; short: string }[] = [
  { id: 'DOUYIN_LIFE', label: '抖音生活服务', short: '抖音' },
  { id: 'MEITUAN_CATERING', label: '美团餐饮到店', short: '美团' },
  { id: 'TAOBAO_SHANGOU_INSTORE', label: '淘宝闪购到店', short: '淘宝闪购' },
];
export const costingUnits = [
  { id: 'g', label: '克 g' }, { id: 'kg', label: '千克 kg' }, { id: 'ml', label: '毫升 ml' }, { id: 'l', label: '升 L' },
  { id: 'piece', label: '个' }, { id: 'portion', label: '份' }, { id: 'bag', label: '袋' }, { id: 'bottle', label: '瓶' },
];
export const variableCategories: { id: VariableCategory; label: string }[] = [
  { id: 'packaging', label: '包材' }, { id: 'seasoning', label: '调味' }, { id: 'labor', label: '每份人工' }, { id: 'energy', label: '每份能源' }, { id: 'other', label: '其他' },
];
export const feeKinds: { id: FeeKind; label: string }[] = [
  { id: 'platform', label: '平台服务' }, { id: 'influencer', label: '达人佣金' }, { id: 'payment', label: '支付服务' }, { id: 'tax', label: '税费' }, { id: 'other', label: '其他' },
];
export const feeBases: { id: FeeBasis; label: string }[] = [
  { id: 'sale_price', label: '套餐售价' }, { id: 'customer_paid', label: '顾客实付' }, { id: 'merchant_receivable', label: '商家应收' },
];

export interface IngredientDraft extends Omit<IngredientInput, 'purchase_price_fen' | 'yield_bps'> { purchase_price: string; yield_percent: string }
export interface VariableDraft extends Omit<VariableInput, 'amount_fen'> { amount: string }
export interface OverheadDraft extends Omit<OverheadInput, 'monthly_cost_fen'> { monthly_cost: string }
export interface FeeDraft extends Omit<CostingFee, 'rate_bps' | 'fixed_fen'> { rate: string; fixed: string }
export interface ChannelDraft extends Omit<CostingChannel, 'fees'> { fees: FeeDraft[] }
export interface CostingDraft extends Omit<WorksheetInput, 'sale_price_fen' | 'merchant_discount_fen' | 'platform_subsidy_fen' | 'target_margin_bps' | 'monthly_volume' | 'ingredients' | 'variable_costs' | 'overheads' | 'channels'> {
  sale_price: string; merchant_discount: string; platform_subsidy: string; target_margin: string; monthly_volume: string;
  ingredients: IngredientDraft[]; variable_costs: VariableDraft[]; overheads: OverheadDraft[]; channels: ChannelDraft[];
}
const uuid = () => crypto.randomUUID();
export function newIngredient(): IngredientDraft {
  return { id: uuid(), dish: '', name: '', purchase_price: '', purchase_quantity: '', purchase_unit: 'kg', usage_quantity: '', usage_unit: 'g', yield_percent: '100.00' };
}
export function newFee(): FeeDraft { return { id: uuid(), name: '', kind: 'platform', rate: '', fixed: '0.00', basis: 'customer_paid' }; }
export function blankCosting(): CostingDraft {
  return { name: '', note: '', data_source: 'merchant', selected_platform: 'DOUYIN_LIFE', sale_price: '', merchant_discount: '0.00', platform_subsidy: '0.00', target_margin: '30.00', monthly_volume: '', costs_reviewed: false,
    ingredients: [newIngredient()], variable_costs: [], overheads: [], channels: costingPlatforms.map(({ id }) => ({ platform: id, rates_reviewed: false, fees: [] })) };
}
export function draftFromInput(data: WorksheetInput): CostingDraft {
  return { name: data.name, note: data.note, data_source: data.data_source, selected_platform: data.selected_platform,
    sale_price: fenToYuan(data.sale_price_fen), merchant_discount: fenToYuan(data.merchant_discount_fen), platform_subsidy: fenToYuan(data.platform_subsidy_fen), target_margin: fenToYuan(data.target_margin_bps), monthly_volume: data.monthly_volume === null ? '' : String(data.monthly_volume), costs_reviewed: data.costs_reviewed,
    ingredients: data.ingredients.map(({ purchase_price_fen, yield_bps, ...row }) => ({ ...row, purchase_price: fenToYuan(purchase_price_fen), yield_percent: fenToYuan(yield_bps) })),
    variable_costs: data.variable_costs.map(({ amount_fen, ...row }) => ({ ...row, amount: fenToYuan(amount_fen) })),
    overheads: data.overheads.map(({ monthly_cost_fen, ...row }) => ({ ...row, monthly_cost: fenToYuan(monthly_cost_fen) })),
    channels: data.channels.map(channel => ({ ...channel, fees: channel.fees.map(({ rate_bps, fixed_fen, ...row }) => ({ ...row, rate: fenToYuan(rate_bps), fixed: fenToYuan(fixed_fen) })) })) };
}

export function exampleCosting(): CostingDraft {
  const draft = blankCosting();
  return { ...draft, name: '招牌现炒双人套餐', data_source: 'example', note: '演示用采购价、用量与渠道费率，非真实门店成本。', sale_price: '79.90', merchant_discount: '10.00', platform_subsidy: '2.00', target_margin: '25.00', monthly_volume: '3000',
    ingredients: [
      { ...newIngredient(), dish: '辣椒炒鸡', name: '鸡腿肉', purchase_price: '18.00', purchase_quantity: '1', usage_quantity: '500', yield_percent: '90.00' },
      { ...newIngredient(), dish: '辣椒炒鸡', name: '青椒', purchase_price: '6.00', purchase_quantity: '500', purchase_unit: 'g', usage_quantity: '150', yield_percent: '85.00' },
      { ...newIngredient(), dish: '双人米饭', name: '大米', purchase_price: '6.00', purchase_quantity: '1', usage_quantity: '250' },
      { ...newIngredient(), dish: '例汤', name: '汤料', purchase_price: '15.00', purchase_quantity: '1', usage_quantity: '80', yield_percent: '95.00' },
    ],
    variable_costs: [{ id: uuid(), category: 'packaging', name: '餐盒与餐具', amount: '0.80' }, { id: uuid(), category: 'seasoning', name: '油盐酱料', amount: '1.20' }, { id: uuid(), category: 'labor', name: '计件人工', amount: '2.00' }, { id: uuid(), category: 'energy', name: '每份燃气', amount: '0.50' }],
    overheads: [{ id: uuid(), name: '月房租', monthly_cost: '8000.00' }, { id: uuid(), name: '固定人工', monthly_cost: '12000.00' }, { id: uuid(), name: '基础水电', monthly_cost: '1500.00' }],
    channels: costingPlatforms.map(({ id }, index) => ({ platform: id, rates_reviewed: false, fees: [{ id: uuid(), name: '示例服务费', kind: 'platform', rate: ['3.00', '4.00', '3.50'][index], fixed: '0.00', basis: 'customer_paid' }] })),
  };
}

export function copyCosting(draft: CostingDraft): CostingDraft {
  return { ...draft, name: `${draft.name || '未命名套餐'}（本店副本）`.slice(0, 80), data_source: 'merchant', costs_reviewed: false,
    ingredients: draft.ingredients.map(row => ({ ...row, id: uuid() })), variable_costs: draft.variable_costs.map(row => ({ ...row, id: uuid() })), overheads: draft.overheads.map(row => ({ ...row, id: uuid() })),
    channels: draft.channels.map(channel => ({ ...channel, rates_reviewed: false, fees: channel.fees.map(row => ({ ...row, id: uuid() })) })) };
}
export function costingFromProduct(product: Product): CostingDraft | null {
  if (!product.package_input) return null;
  const data = product.package_input;
  return { ...blankCosting(), name: data.package_name || product.name, data_source: product.mode === 'MOCK' ? 'example' : 'merchant',
    note: `来自${product.name}已录入的每份成本；未提供原始采购与损耗明细，待本店重新核对。`,
    sale_price: fenToYuan(data.reference_price_fen), target_margin: fenToYuan(data.target_margin_bps),
    ingredients: data.contents.map(row => ({ id: uuid(), dish: row.name, name: `${row.name}（已录成本）`, purchase_price: fenToYuan(row.unit_ingredient_cost_fen), purchase_quantity: '1', purchase_unit: 'portion', usage_quantity: String(row.quantity), usage_unit: 'portion', yield_percent: '100.00' })),
    variable_costs: [{ id: uuid(), category: 'packaging', name: '已录包装成本', amount: fenToYuan(data.packaging_cost_fen) }],
  };
}

const MAX_MONEY_FEN = 1_000_000_000_000;
const MAX_QUANTITY = 1_000_000_000;
const MAX_MONTHLY_VOLUME = 1_000_000;
function unitGroup(unit: string) { return ['g', 'kg'].includes(unit) ? 'mass' : ['ml', 'l'].includes(unit) ? 'volume' : unit; }
function quantity(value: string) {
  const normalized = value.trim();
  const number = Number(normalized);
  return /^\d+(?:\.\d{1,6})?$/.test(normalized) && Number.isFinite(number) && number > 0 && number <= MAX_QUANTITY;
}
export function worksheetInput(draft: CostingDraft): { input: WorksheetInput | null; error: string } {
  const fail = (error: string) => ({ input: null, error });
  if (!draft.name.trim()) return fail('填写套餐名称后开始核算。');
  if (draft.name.trim().length > 100) return fail('套餐名称最多 100 个字。');
  if (draft.note.trim().length > 2000) return fail('备注最多 2000 个字。');
  const sale = parseYuan(draft.sale_price), discount = parseYuan(draft.merchant_discount), subsidy = parseYuan(draft.platform_subsidy), target = parseYuan(draft.target_margin);
  if (sale === null || discount === null || subsidy === null || sale > MAX_MONEY_FEN || discount > MAX_MONEY_FEN || subsidy > MAX_MONEY_FEN) return fail('售价、商家优惠和到账补贴需填写 0 至 10000000000.00 元，最多两位小数。');
  if (discount > sale) return fail('商家优惠不能超过套餐售价。');
  if (target === null || target > 10000) return fail('目标利润率需填写 0% 至 100%，最多两位小数。');
  let volume: number | null = null;
  if (draft.monthly_volume.trim()) {
    volume = Number(draft.monthly_volume.trim());
    if (!/^\d+$/.test(draft.monthly_volume.trim()) || !Number.isSafeInteger(volume) || volume <= 0 || volume > MAX_MONTHLY_VOLUME) return fail('本套餐预计月核销量需填写 1 至 1000000 的正整数，尚不确定可留空。');
  }
  if (draft.ingredients.length > 100 || draft.variable_costs.length > 30 || draft.overheads.length > 30 || draft.channels.length !== 3) return fail('明细行数量或渠道设置不完整，请刷新后重试。');
  const identifiers = new Set<string>();
  const checkId = (id: string, label: string) => {
    if (!id || id.length > 64 || identifiers.has(id)) return `${label}的明细编号无效或重复。`;
    identifiers.add(id);
    return '';
  };
  const ingredients: IngredientInput[] = [];
  for (const [index, row] of draft.ingredients.entries()) {
    const price = parseYuan(row.purchase_price), yieldBps = parseYuan(row.yield_percent);
    const label = `食材第 ${index + 1} 行${row.name ? `「${row.name}」` : ''}`;
    const idError = checkId(row.id, label);
    if (idError) return fail(idError);
    if (!row.name.trim() || row.name.trim().length > 100 || row.dish.trim().length > 100 || price === null || price > MAX_MONEY_FEN || !quantity(row.purchase_quantity) || row.purchase_quantity.trim().length > 32 || !quantity(row.usage_quantity) || row.usage_quantity.trim().length > 32) return fail(`${label}需填写名称、采购价、采购数量与净用量；名称最多 100 个字，数量不超过 1000000000 且最多六位小数。`);
    if (unitGroup(row.purchase_unit) !== unitGroup(row.usage_unit)) return fail(`${label}的采购与用量单位不兼容。`);
    if (yieldBps === null || yieldBps <= 0 || yieldBps > 10000) return fail(`${label}的出成率需大于 0% 且不超过 100%。`);
    ingredients.push({ id: row.id, dish: row.dish.trim(), name: row.name.trim(), purchase_price_fen: price, purchase_quantity: row.purchase_quantity.trim(), purchase_unit: row.purchase_unit, usage_quantity: row.usage_quantity.trim(), usage_unit: row.usage_unit, yield_bps: yieldBps });
  }
  const variable_costs: VariableInput[] = [];
  for (const row of draft.variable_costs) {
    const amount = parseYuan(row.amount);
    const idError = checkId(row.id, '每份其他成本');
    if (idError) return fail(idError);
    if (!row.name.trim() || row.name.trim().length > 100 || amount === null || amount > MAX_MONEY_FEN) return fail('每份其他成本需填写不超过 100 个字的名称和 0 至 10000000000.00 元金额，没有成本请删除该行。');
    variable_costs.push({ id: row.id, name: row.name.trim(), category: row.category, amount_fen: amount });
  }
  const overheads: OverheadInput[] = [];
  for (const row of draft.overheads) {
    const amount = parseYuan(row.monthly_cost);
    const idError = checkId(row.id, '本套餐承担的月固定费用');
    if (idError) return fail(idError);
    if (!row.name.trim() || row.name.trim().length > 100 || amount === null || amount > MAX_MONEY_FEN) return fail('本套餐承担的月固定费用需填写不超过 100 个字的名称和 0 至 10000000000.00 元金额，没有费用请删除该行。');
    overheads.push({ id: row.id, name: row.name.trim(), monthly_cost_fen: amount });
  }
  const channels: CostingChannel[] = [];
  for (const channel of draft.channels) {
    const fees: CostingFee[] = [];
    for (const row of channel.fees) {
      const rate = parseYuan(row.rate), fixed = parseYuan(row.fixed);
      const idError = checkId(row.id, `${channel.platform} 渠道费用`);
      if (idError) return fail(idError);
      if (!row.name.trim() || row.name.trim().length > 100 || rate === null || rate > 10000 || fixed === null || fixed > MAX_MONEY_FEN) return fail('渠道费用需填写不超过 100 个字的名称、0% 至 100% 的费率和不超过 10000000000.00 元的每份固定费；没有费率或固定费请明确填 0。');
      fees.push({ id: row.id, name: row.name.trim(), kind: row.kind, rate_bps: rate, fixed_fen: fixed, basis: row.basis });
    }
    channels.push({ platform: channel.platform, rates_reviewed: channel.rates_reviewed, fees });
  }
  return { input: { name: draft.name.trim(), note: draft.note.trim(), data_source: draft.data_source, selected_platform: draft.selected_platform, sale_price_fen: sale, merchant_discount_fen: discount, platform_subsidy_fen: subsidy, target_margin_bps: target, monthly_volume: volume, costs_reviewed: draft.costs_reviewed, ingredients, variable_costs, overheads, channels }, error: '' };
}

export function costingKey(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(costingKey).join(',')}]`;
  if (value !== null && typeof value === 'object') return `{${Object.entries(value as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => `${JSON.stringify(key)}:${costingKey(item)}`).join(',')}}`;
  return JSON.stringify(value);
}
