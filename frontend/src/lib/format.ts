export const qualityLabel = (value?: string) => ({ COMPLETE: '数据完整', PARTIAL: '部分数据', MISSING: '字段缺失', NOT_IN_SCOPE: '未纳入口径', UNAVAILABLE: '暂不可用', INCOMPLETE: '数据不完整' }[value ?? ''] ?? value ?? '等待数据');
export const modeLabel = (value?: string) => value === 'LIVE' || value === 'DOUYIN_PRODUCTION' ? '真实数据' : '模拟数据';
export const statusLabel = (value?: string) => ({ queued: '等待执行', running: '正在处理', succeeded: '已完成', partial: '部分完成', failed: '执行失败', blocked: '待处理阻塞', cancelled: '已取消', timed_out: '执行超时', REGISTERED: '已登记 · 待授权', READY: '连接就绪', NEED_AUTH: '待官方授权', PERMISSION_MISSING: '缺少接口权限', UNSUPPORTED_ACCOUNT: '账户结构不支持', CHECKING: '正在检查', CHECK_FAILED: '检查失败', DEGRADED: '连接已降级', DRAFT: '待确认', VALIDATED: '校验通过 · 待确认', CONFIRMED: '已确认', INVALID: '校验未通过', SUPPORTED: '支持测算', SINGLE_SKU: '单 SKU 套餐' }[value ?? ''] ?? value ?? '待检查');
export function dateTime(value?: string | null) {
  if (!value) return '尚未同步';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(date);
}
export function readable(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'object') {
    if ('message' in value) return String(value.message);
    if ('reason' in value) return String(value.reason);
    return JSON.stringify(value, null, 2);
  }
  return String(value);
}
export const isTerminal = (status: string) => ['succeeded', 'partial', 'failed', 'blocked', 'cancelled', 'timed_out'].includes(status);
