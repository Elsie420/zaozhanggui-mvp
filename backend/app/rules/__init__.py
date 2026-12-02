"""Deterministic accounting facts and ingredient/packaging margin rules."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

RULE_VERSION = '2026-11-17.r1'
SHANGHAI = timezone(timedelta(hours=8))


def _positive_integer(value, label, *, zero=False):
    if type(value) is not int or value < (0 if zero else 1):
        raise ValueError(f'{label} 必须为{"非负" if zero else "正"}整数')
    return value


def _percent(price, cost):
    return str((Decimal(price - cost) / Decimal(price) * 100).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))


def calculate_package(contents, packaging_cost_fen, reference_price_fen, target_margin_bps):
    _positive_integer(packaging_cost_fen, '包装成本', zero=True)
    _positive_integer(reference_price_fen, '参考售价')
    _positive_integer(target_margin_bps, '目标毛利率', zero=True)
    if target_margin_bps >= 10000:
        raise ValueError('目标毛利率必须小于100%')
    if not isinstance(contents, list) or not contents:
        raise ValueError('请补录套餐内容和食材成本')
    cost = packaging_cost_fen
    for item in contents:
        if not isinstance(item, dict):
            raise ValueError('套餐内容必须是对象')
        quantity = _positive_integer(item.get('quantity'), '数量')
        unit_cost = _positive_integer(item.get('unit_ingredient_cost_fen'), '单份食材成本', zero=True)
        cost += quantity * unit_cost
    minimum = max(1, int((Decimal(cost) * 10000 / (10000 - target_margin_bps)).to_integral_value(rounding=ROUND_CEILING)))
    meets_target = (reference_price_fen - cost) * 10000 >= reference_price_fen * target_margin_bps
    recommended = None if meets_target else ((minimum + 99) // 100) * 100
    return {'total_cost_fen': cost, 'current_margin_percent': _percent(reference_price_fen, cost),
            'minimum_price_fen': minimum, 'recommended_price_fen': recommended,
            'recommended_margin_percent': None if recommended is None else _percent(recommended, cost),
            'target_margin_bps': target_margin_bps, 'reference_price_fen': reference_price_fen, 'rule_version': RULE_VERSION}


def validate_draft(price_fen, calculation):
    errors = []
    if type(price_fen) is not int or price_fen <= 0:
        errors.append('草稿售价必须是正整数分')
    if not isinstance(calculation, dict) or type(calculation.get('minimum_price_fen')) is not int or type(calculation.get('total_cost_fen')) is not int:
        errors.append('缺少当前成本测算结果')
    elif type(price_fen) is int and price_fen < calculation['minimum_price_fen']:
        errors.append(f'草稿售价低于成本及目标毛利率要求的最低售价 {calculation["minimum_price_fen"]} 分')
    return {'valid': not errors, 'errors': errors}


def _on_date(timestamp, business_date):
    if not timestamp:
        return False
    try:
        value = datetime.fromisoformat(timestamp) if isinstance(timestamp, str) else timestamp
        return value.tzinfo is not None and value.astimezone(SHANGHAI).date() == business_date
    except (ValueError, TypeError, AttributeError):
        return False


def _unique(records, key, version=None):
    result = {}
    for i, record in enumerate(records):
        identity = record.get(key) or f'missing-{i}'
        previous = result.get(identity)
        if previous is None or version is None or (record.get(version) or '') >= (previous.get(version) or ''):
            result[identity] = record
    return list(result.values())


def _metric(value, coverage, *, records=None):
    quality = coverage.get('quality', 'UNAVAILABLE')
    metric = {'value': None if quality == 'UNAVAILABLE' else value, 'quality': quality}
    issues = [issue for r in records or [] for issue in r.get('issues', [])]
    if issues and quality == 'COMPLETE':
        metric['quality'] = 'PARTIAL'
    if coverage.get('reason'):
        metric['reason'] = coverage['reason']
    elif issues:
        metric['reason'] = '部分记录缺字段或状态暂不支持，已排除受影响记录'
    metric['evidence_refs'] = list(coverage.get('evidence_refs', []))
    return metric


def calculate_daily(snapshot, business_date):
    if isinstance(business_date, str):
        business_date = date.fromisoformat(business_date)
    coverage = snapshot.get('coverage', {})
    orders = _unique(snapshot.get('orders', []), 'platform_order_id', 'updated_at_platform')
    for index, order in enumerate(orders):
        # Recheck the financial cohort when reading a persisted snapshot too.
        issues = list(order.get('issues', []))
        if order.get('status_raw') not in {0, 1, 100, 101, 150, 200, 201}:
            issues.append('unsupported_order_status')
        if order.get('status_raw') in {1, 200, 201} and (type(order.get('paid_amount_fen')) is not int or order['paid_amount_fen'] < 0 or not order.get('paid_at')):
            issues.append('missing_payment_fact')
        # Keep the caller's snapshot immutable.
        orders[index] = dict(order, issues=issues)
    paid = [o for o in orders if not o.get('issues') and o.get('status_raw') in {1, 200, 201}
            and o.get('platform_order_id') and type(o.get('paid_amount_fen')) is int and o['paid_amount_fen'] >= 0 and _on_date(o.get('paid_at'), business_date)]
    sales = sum(o['paid_amount_fen'] for o in paid)
    verifications = _unique(snapshot.get('verifications', []), 'platform_verify_id')
    count_records = [dict(v, issues=list(set(v.get('issues', [])) - {'missing_verify_amount'})) for v in verifications]
    verified_count = [v for v in count_records if not v.get('issues') and v.get('platform_verify_id') and v.get('effective_status') == 'VERIFIED'
                      and _on_date(v.get('verified_at'), business_date)]
    verified = [v for v in verified_count if type(v.get('amount_fen')) is int and v['amount_fen'] >= 0]
    after_sales = _unique(snapshot.get('after_sales', []), 'platform_after_sale_id')
    successes = [a for a in after_sales if not a.get('issues') and a.get('platform_after_sale_id') and a.get('normalized_status') == 'SUCCESS'
                 and a.get('completed_business_date') == business_date.isoformat() and a.get('date_filter_verified')]
    order_cov, verify_cov, refund_cov = (coverage.get(k, {}) for k in ('orders', 'verifications', 'after_sales'))
    verify_count_cov = dict(verify_cov, quality=verify_cov.get('count_quality', verify_cov.get('quality', 'UNAVAILABLE')))
    if verify_count_cov['quality'] == 'COMPLETE':
        verify_count_cov.pop('reason', None)
    average = None if not paid else str((Decimal(sales) / 100 / len(paid)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
    metrics = {
        'paid_sales_fen': _metric(sales, order_cov, records=orders),
        'paid_order_count': _metric(len(paid), order_cov, records=orders),
        'average_paid_order_amount_yuan': _metric(average, order_cov, records=orders),
        'effective_verification_count': _metric(len(verified_count), verify_count_cov, records=count_records),
        'effective_verification_amount_fen': _metric(sum(v['amount_fen'] for v in verified), verify_cov, records=verifications),
        'successful_after_sale_order_count': _metric(len(successes), refund_cov, records=after_sales),
        'refund_amount': {'value': None, 'quality': 'NOT_IN_SCOPE', 'reason': '退款金额未纳入本版口径'},
    }
    qualities = [m['quality'] for m in metrics.values() if m['quality'] != 'NOT_IN_SCOPE']
    quality = 'COMPLETE' if all(q == 'COMPLETE' for q in qualities) else 'UNAVAILABLE' if all(q == 'UNAVAILABLE' for q in qualities) else 'PARTIAL'
    insights = []
    if quality != 'COMPLETE':
        insights.append('部分数据缺失或暂不可用，请查看指标质量与来源记录。')
    if len(paid) < 20:
        insights.append('支付订单样本不足20笔，本版不生成环比增幅告警。')
    return {'metrics': metrics, 'quality': quality, 'insights': insights, 'rule_version': RULE_VERSION}
