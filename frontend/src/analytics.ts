import { request } from './api';
import type { DataMode, Platform, PlatformFilter } from './types';

export type AnalyticsIndustry = 'CATERING' | 'BEAUTY' | 'LEISURE' | 'FITNESS' | 'RETAIL' | 'HOTEL' | 'EDUCATION' | 'HOME_SERVICE' | 'AUTO_SERVICE' | 'HEALTH' | 'OTHER';
export interface AnalyticsFilters {
  mode: DataMode;
  platform: PlatformFilter;
  start_date: string;
  end_date: string;
  outlet?: string;
  industry?: AnalyticsIndustry | 'ALL';
}
export interface AnalyticsMetric {
  value: number | null;
  quality: 'COMPLETE' | 'PARTIAL' | 'UNAVAILABLE';
  covered_rows: number;
  total_rows: number;
  definition: string;
  unit: 'fen' | 'count' | 'bps' | 'multiple';
}
export type AnalyticsMetrics = Record<string, AnalyticsMetric>;
export interface AnalyticsDashboard {
  mode: DataMode;
  start_date: string;
  end_date: string;
  source_label: string;
  data_as_of: string | null;
  filters: {
    outlets: { outlet: string; industry: AnalyticsIndustry }[];
    industries: AnalyticsIndustry[];
    platforms: Platform[];
  };
  summary: AnalyticsMetrics;
  comparison: AnalyticsMetrics;
  comparison_start_date: string;
  comparison_end_date: string;
  trend: { date: string; metrics: AnalyticsMetrics }[];
  platform_breakdown: { platform: Platform; metrics: AnalyticsMetrics }[];
  outlet_breakdown: { outlet: string; industry: AnalyticsIndustry; metrics: AnalyticsMetrics }[];
  coverage: { actual_rows: number; expected_rows: number; missing_rows: number; covered_days: number; selected_days: number };
  warnings: string[];
  rows_count: number;
}
export const analyticsRawMetricKeys = [
  'paid_gmv_fen', 'paid_order_count', 'refund_amount_fen', 'refund_order_count', 'paid_cohort_refund_order_count',
  'verification_amount_fen', 'verification_count', 'ad_spend_fen', 'ad_attributed_gmv_fen', 'platform_fee_fen',
  'fulfillment_cost_fen', 'other_cost_fen', 'exposure_count', 'visit_count', 'new_customer_count', 'returning_customer_count',
] as const;
export type AnalyticsRawMetric = typeof analyticsRawMetricKeys[number];
export type AnalyticsRow = {
  business_date: string;
  outlet: string;
  industry: AnalyticsIndustry;
  platform: Platform;
} & Partial<Record<AnalyticsRawMetric, number | null>>;
export interface AnalyticsImportPreview {
  rows: AnalyticsRow[];
  content_hash: string;
  insert_count: number;
  replace_count: number;
  unchanged_count: number;
}
export interface AnalyticsImportResult {
  import_id?: string;
  insert_count: number;
  replace_count: number;
  unchanged_count: number;
}

function query(filters: AnalyticsFilters) {
  const values = new URLSearchParams({ mode: filters.mode, platform: filters.platform, start_date: filters.start_date, end_date: filters.end_date });
  if (filters.outlet && filters.outlet !== 'ALL') values.set('outlet', filters.outlet);
  if (filters.industry && filters.industry !== 'ALL') values.set('industry', filters.industry);
  return values.toString();
}
export const analyticsApi = {
  dashboard: (filters: AnalyticsFilters, signal?: AbortSignal) => request<AnalyticsDashboard>(`/analytics/dashboard?${query(filters)}`, { signal }),
  parseCsv: (csv_text: string, signal?: AbortSignal) => request<{ rows: AnalyticsRow[] }>('/analytics/imports/parse', { method: 'POST', body: { csv_text }, signal }),
  preview: (rows: AnalyticsRow[], signal?: AbortSignal) => request<AnalyticsImportPreview>('/analytics/imports/preview', { method: 'POST', body: { rows }, signal }),
  confirm: (rows: AnalyticsRow[], expected_hash: string) => request<AnalyticsImportResult>('/analytics/imports/confirm', { method: 'POST', body: { rows, expected_hash } }),
  export: (filters: AnalyticsFilters) => request<{ filename: string; content: string }>(`/analytics/export?${query(filters)}`),
  template: () => request<{ filename: string; content: string }>('/analytics/template'),
};

export const analyticsIndustries: { id: AnalyticsIndustry; label: string }[] = [
  { id: 'CATERING', label: '餐饮茶饮' }, { id: 'BEAUTY', label: '丽人美业' }, { id: 'LEISURE', label: '休闲娱乐' },
  { id: 'FITNESS', label: '运动健身' }, { id: 'RETAIL', label: '实体零售' }, { id: 'HOTEL', label: '酒店住宿' },
  { id: 'EDUCATION', label: '教育培训' }, { id: 'HOME_SERVICE', label: '家政服务' }, { id: 'AUTO_SERVICE', label: '汽车服务' },
  { id: 'HEALTH', label: '健康服务' }, { id: 'OTHER', label: '其他到店' },
];
export function industryLabel(industry: string) { return analyticsIndustries.find(item => item.id === industry)?.label ?? industry; }
export const analyticsMetricLabels: Record<string, string> = {
  paid_gmv_fen: '支付销售额', paid_order_count: '支付订单数', refund_amount_fen: '退款金额', refund_order_count: '退款订单数',
  paid_cohort_refund_order_count: '支付归属退款订单数', refund_rate_bps: '支付订单退款率', refund_amount_ratio_bps: '当期退付金额比',
  verification_amount_fen: '有效核销金额', verification_count: '有效核销次数', ad_spend_fen: '投放费用',
  ad_attributed_gmv_fen: '投放归因支付金额', platform_fee_fen: '平台费用', fulfillment_cost_fen: '履约成本', other_cost_fen: '其他费用',
  exposure_count: '曝光次数', visit_count: '访问次数', new_customer_count: '新客人数', returning_customer_count: '老客人数',
  net_inflow_fen: '支付减退款净流入', average_order_fen: '支付客单价', roas_x100: '投放产出比 ROAS',
  contribution_profit_fen: '核销口径预计贡献', repeat_customer_rate_bps: '老客占比',
};
