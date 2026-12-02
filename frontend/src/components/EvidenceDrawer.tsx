import { useEffect, useState } from 'react';
import { api, errorMessage } from '../api';
import type { Evidence, Metric, Report } from '../types';
import { dateTime, modeLabel, qualityLabel, readable } from '../lib/format';
import { money } from '../lib/money';
import { Badge, Drawer, ErrorBox, Loading } from './UI';
import { evidenceReports, platformLabel } from '../lib/platform';

const labels: Record<string, string> = { platform_order_id: '平台订单 ID', order_id: '订单 ID', paid_amount_fen: '支付金额', pay_amount_fen: '支付金额', payment_time: '支付时间', paid_at: '支付时间', pay_time: '支付时间', status: '状态', order_status: '订单状态', platform_product_id: '平台商品 ID', product_id: '商品 ID', product_name: '商品名称', verification_id: '核销记录 ID', verify_id: '核销 ID', certificate_id: '券 ID', amount_fen: '金额', verify_time: '核销时间', verified_at: '核销时间', revoked: '是否撤销', is_revoked: '是否撤销', effective: '是否有效', after_sale_id: '售后单 ID', refund_status: '退款状态', success_time: '成功时间', updated_at: '更新时间', created_at: '创建时间', id: '记录 ID', source_scope_id: '数据源 ID' };
const definitions: Record<string, string> = { paid_sales_fen: '按业务日支付成功的订单汇总支付金额。已退款订单仍保留原支付事实，支付销售额不等于结算到账或净利润。', paid_order_count: '按支付时间统计支付成功的去重订单数，退款不会抹去支付事实。', average_paid_order_amount_yuan: '支付销售额 ÷ 支付订单数；无支付订单时客单价不可计算。', effective_verification_count: '按业务日统计有效核销券数，已撤销核销不计入。', effective_verification_amount_fen: '汇总业务日内有效核销记录对应的履约金额，独立于支付销售口径。', successful_after_sale_order_count: '按业务日成功状态统计去重售后单数；售后单数不等于退款订单金额。', refund_amount: '退款金额未纳入本版口径；不以零元替代缺少或未经验证的数据。' };
const billLabels: Record<string, string> = { ticket_digest: '券标识摘要（已脱敏）', platform_use_trans_id: '平台用券流水 ID', order_sub_type: '账单业务类型', amount_unit: '金额单位', bill_date_raw: '账单日期（原值）', use_time_raw: '使用时间（原值）', refund_time_raw: '退款时间（原值）', reverse_time_raw: '冲正时间（原值）', sale_price_raw: '账单销售价（原值）', settle_amount_raw: '结算金额（原值）', buyer_amount_raw: '买家金额（原值）' };
type EvidenceTab = 'orders' | 'verifications' | 'after_sales' | 'bills';

export function EvidenceRecords({ data, sourceReport, metricKey }: { data: Evidence; sourceReport: Report; metricKey: string }) {
  const hasBills = sourceReport.platform === 'TAOBAO_SHANGOU_INSTORE' && Array.isArray(data.bills);
  const [tab, setTab] = useState<EvidenceTab>(hasBills ? 'bills' : metricKey.includes('verification') ? 'verifications' : metricKey.includes('sale_order') ? 'after_sales' : 'orders');
  const tabs: [EvidenceTab, string][] = [['orders', '支付订单'], ['verifications', '核销记录'], ['after_sales', '售后记录']];
  if (hasBills) tabs.push(['bills', '到店账单']);
  const rows = data[tab] ?? [];
  const keys = [...new Set(rows.flatMap(row => Object.keys(row)))].filter(key => tab === 'bills' ? Object.prototype.hasOwnProperty.call(billLabels, key) : !['tenant_id', 'store_id', 'source_scope_id', 'raw_payload'].includes(key));
  const billCoverage = data.coverage.bills;
  const billQuality = billCoverage && typeof billCoverage === 'object' && 'quality' in billCoverage ? String(billCoverage.quality) : undefined;
  function cell(key: string, value: unknown) {
    if (tab === 'bills') {
      if (key === 'amount_unit' && value === 'UNCONFIRMED') return '未确认';
      if (key === 'order_sub_type') return value === 'IN_STORE_TICKET_SETTLE' ? '到店券结算' : value === 'IN_STORE_TICKET_REFUND' ? '到店券退结算' : readable(value);
      return readable(value);
    }
    return key.endsWith('_fen') ? `¥${money(value as number)}` : typeof value === 'boolean' ? value ? '是' : '否' : readable(value);
  }
  return <><div className="tabs">{tabs.map(([value, label]) => <button key={value} className={tab === value ? 'active' : ''} onClick={() => setTab(value)}>{label}<span>{data[value]?.length ?? 0}</span></button>)}</div>{tab === 'bills' && <section className="subtle-panel"><Badge tone={billQuality === 'COMPLETE' ? 'green' : 'orange'}>{qualityLabel(billQuality)}</Badge><p>金额单位未确认，不计入支付/核销指标。</p><p className="small muted">账单金额按来源原值展示，结算及退结算记录不替代支付、核销或退款事实。</p></section>}{rows.length ? <div className="table-scroll"><table className="data-table"><thead><tr>{keys.map(key => <th key={key}>{tab === 'bills' ? billLabels[key] : labels[key] ?? key}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={index}>{keys.map(key => <td key={key}>{cell(key, row[key])}</td>)}</tr>)}</tbody></table></div> : <div className="subtle-panel"><p>本业务日没有此类来源记录。</p><p className="muted small">是否完整请以覆盖信息和指标质量为准。</p></div>}<details className="technical-details"><summary>数据覆盖与来源范围</summary><p>当前源：{sourceReport.source_scope_id}</p><pre>{readable(data.coverage)}</pre></details></>;
}
export function EvidenceDrawer({ report, metricKey, title, onClose }: { report: Report; metricKey: string; title: string; onClose: () => void }) {
  const sources = evidenceReports(report);
  const [sourceId, setSourceId] = useState(sources[0]?.id ?? '');
  const sourceReport = sources.find(value => value.id === sourceId) ?? sources[0];
  const [data, setData] = useState<Evidence | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => { let active = true; setError(''); setData(null); if (!sourceReport) return; api.evidence(sourceReport.id).then(value => { if (active) setData(value); }).catch(reason => { if (active) setError(errorMessage(reason)); }); return () => { active = false; }; }, [sourceReport?.id, retry]);
  const metric: Metric | undefined = report.metrics[metricKey];
  const selectedMetric = sourceReport?.metrics[metricKey];
  return <Drawer title={`${title} · 来源与口径`} eyebrow={`${report.business_date} / ${modeLabel(report.mode)}`} onClose={onClose} wide>
    <div className="evidence-source-picker"><label>查看平台证据 <select aria-label="证据来源平台" value={sourceReport?.id ?? ''} onChange={event => setSourceId(event.target.value)}>{sources.map(value => <option key={value.id} value={value.id}>{platformLabel(value.platform)} · v{value.revision}</option>)}</select></label><p className="small muted">每个平台独立保留来源记录与数据截至时间。</p>{report.platform === 'ALL' && <p className="small">已覆盖：{metric?.covered_platforms?.map(platformLabel).join('、') || '以各平台指标质量为准'}；部分覆盖：{metric?.partial_platforms?.map(value => `${platformLabel(value.platform)}：${value.reason}`).join('；') || '无'}</p>}{metric?.excluded_platforms?.length ? <p className="small orange-text">指标排除项：{metric.excluded_platforms.map(value => `${platformLabel(value.platform)}：${value.reason}`).join('；')}</p> : null}{report.excluded_platforms?.map(value => <p key={value.platform} className="small orange-text">{platformLabel(value.platform)}：{value.reason}</p>)}</div>
    <section className="evidence-definition"><Badge tone={selectedMetric?.quality === 'COMPLETE' ? 'green' : 'orange'}>{qualityLabel(selectedMetric?.quality)}</Badge><p>{definitions[metricKey]}</p>{selectedMetric?.reason && <p className="muted">{selectedMetric.reason}</p>}<span className="small muted">{platformLabel(sourceReport?.platform)} · 截至 {dateTime(sourceReport?.as_of)} · 日报版本 {sourceReport?.revision ?? '—'}</span></section>
    <ErrorBox message={error} onRetry={() => setRetry(value => value + 1)} />
    {!sourceReport ? <p className="subtle-panel">没有可查看的单平台来源日报，未纳入的平台不会生成虚构证据。</p> : !data && !error ? <Loading text="正在读取本店来源记录…" /> : data && <EvidenceRecords key={sourceReport.id} data={data} sourceReport={sourceReport} metricKey={metricKey} />}
  </Drawer>;
}
