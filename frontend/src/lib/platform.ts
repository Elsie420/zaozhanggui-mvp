import type { Connection, DataMode, Platform, PlatformFilter, Product, Report } from '../types';
export const platforms: Platform[] = ['DOUYIN_LIFE', 'MEITUAN_CATERING', 'TAOBAO_SHANGOU_INSTORE'];
export const platformLabel = (platform?: string) => ({ ALL: '全部平台', DOUYIN_LIFE: '抖音生活服务', MEITUAN_CATERING: '美团餐饮到店', TAOBAO_SHANGOU_INSTORE: '淘宝闪购到店' }[platform ?? 'DOUYIN_LIFE'] ?? platform ?? '抖音生活服务');
export const connectionPlatform = (connection: Connection): Platform => connection.platform ?? connection.active_source?.platform ?? 'DOUYIN_LIFE';
export function syncTargets(connections: Connection[], platform: PlatformFilter, mode: DataMode): Platform[] { return connections.filter(connection => (platform === 'ALL' || connectionPlatform(connection) === platform) && connection.active_source?.mode === mode).map(connectionPlatform); }
export function supportsCost(product: Product) { return (product.platform ?? 'DOUYIN_LIFE') === 'DOUYIN_LIFE' && !/UNSUPPORTED|MULTI_SKU|NO_SKU/.test(product.support_status); }
export function evidenceReports(report: Report): Report[] { return report.platform === 'ALL' || report.source_scope_id === 'ALL' || report.id.startsWith('fusion:') ? report.platform_breakdown ?? [] : [report]; }
