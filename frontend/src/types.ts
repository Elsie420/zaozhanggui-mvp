export type SessionRole = 'OWNER' | 'ADMIN';
export type Platform = 'DOUYIN_LIFE' | 'MEITUAN_CATERING' | 'TAOBAO_SHANGOU_INSTORE';
export type PlatformFilter = Platform | 'ALL';
export type DataMode = 'MOCK' | 'LIVE';
interface SessionBase { user: { display_name: string }; csrf_token: string; demo_only: boolean; token?: string }
export type Session = SessionBase & (
  | { role: 'OWNER'; store: { id: string; name: string } }
  | { role: 'ADMIN'; store: null }
);
export interface AdminRuntimeStatus { status: 'ok' | 'not_ready'; database: boolean; migration: boolean; worker: boolean; demo_only: boolean }
export interface Source { id: string; platform?: Platform; mode: string; scenario: string; business_date: string; as_of: string; dataset_version: string }
export interface Connection { id: string; platform?: Platform; alias: string; registered_account_id: string | null; status: string; mode_version: number; active_source: Source | null; demo_only: boolean; live_ready: boolean; live_blockers: (string | { code?: string; message?: string })[]; last_sync_at: string | null }
export interface PlatformCoverage { platform: Platform; reason: string }
export interface Metric { value: number | string | null; quality: string; reason?: string; evidence_refs?: unknown[]; covered_platforms?: Platform[]; excluded_platforms?: PlatformCoverage[]; partial_platforms?: PlatformCoverage[] }
export interface Insight { title?: string; message?: string; description?: string; severity?: string; evidence_refs?: unknown[] }
export interface Report { id: string; platform?: PlatformFilter; business_date: string; as_of: string | null; source_scope_id: string; mode: string; quality: string; revision: number; metrics: Record<string, Metric>; insights: (Insight | string)[]; explanation_mode: string; platform_breakdown?: Report[]; excluded_platforms?: { platform: Platform; reason: string }[] }
export interface Evidence { orders: Record<string, unknown>[]; verifications: Record<string, unknown>[]; after_sales: Record<string, unknown>[]; bills?: Record<string, unknown>[]; coverage: Record<string, unknown> }
export interface PackageItem { name: string; quantity: number; unit_ingredient_cost_fen: number }
export interface PackageInput { package_name: string; contents: PackageItem[]; packaging_cost_fen: number; reference_price_fen: number; target_margin_bps: number; single_sku_confirmed: boolean; version?: number; source?: string; confirmed_at?: string }
export interface Calculation { total_cost_fen?: number; ingredient_cost_fen?: number; packaging_cost_fen?: number; reference_price_fen?: number; minimum_price_fen?: number; recommended_price_fen?: number; current_margin_bps?: number; target_margin_bps?: number; draft_margin_bps?: number; [key: string]: unknown }
export interface Product { id: string; platform?: Platform; mode?: string; platform_product_id: string; name: string; support_status: string; package_input: PackageInput | null; cost: Calculation | null; proposal: (Calculation & { status?: string; reason?: string; message?: string; draft_id?: string }) | null; draft: Draft | null }
export interface Draft { id: string; platform?: Platform; product_id: string; version: number; status: string; content_hash: string; content: { title: string; description: string; price_fen: number }; calculation: Calculation; validation: { valid: boolean; errors: (string | { message?: string; code?: string })[] }; source_scope_id: string; mode: string }
export interface Task { task_id: string; task_type: string; status: string; source_scope_id: string | null; progress: Record<string, unknown> | number | null; result: Record<string, unknown> | string | null; error: Record<string, unknown> | string | null; created_at: string; updated_at: string }
export interface TaskEvent { id: string; event_type: string; message: string; created_at: string }
export interface Notice { id: string; title?: string; message?: string; created_at?: string; read_at?: string | null }
export type Page = 'overview' | 'products' | 'connection' | 'media' | 'chat' | 'customer-service';
