"""Merge already-scoped, latest-per-platform daily reports."""

from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

DEFINITIONS = {
    'paid_sales_fen': 'paid_sales.v1',
    'paid_order_count': 'paid_orders.v1',
    'average_paid_order_amount_yuan': 'average_paid_order.v1',
    'effective_verification_count': 'effective_certificates.v1',
    'effective_verification_amount_fen': 'effective_verified_amount.v1',
    'successful_after_sale_order_count': 'successful_after_sales.v1',
}


def aggregate_reports(reports, *, business_date, mode, expected_platforms):
    """Caller owns tenant/store isolation and active-source/revision selection.

    Definitions are mandatory: existing unversioned reports must be explicitly
    translated by a verified platform adapter before entering this function.
    This function never queries history or guesses which revision is current.
    """
    business_date = date.fromisoformat(business_date).isoformat()
    expected = list(expected_platforms)
    if mode not in {'MOCK', 'LIVE'} or not expected or any(not isinstance(p, str) or not p for p in expected) or len(set(expected)) != len(expected):
        raise ValueError('invalid fusion query context')
    eligible, excluded, seen = {}, {}, set()
    for report in reports:
        platform = report['platform']
        if platform in seen:
            raise ValueError(f'duplicate platform: {platform}; select current source and latest report first')
        seen.add(platform)
        reason = None
        if platform not in expected:
            reason = 'PLATFORM_NOT_REQUESTED'
        else:
            for field, value in (('business_date', business_date), ('mode', mode), ('currency', 'CNY')):
                if report.get(field) != value:
                    reason = field.upper() + '_MISMATCH'
                    break
        if reason:
            excluded[platform] = reason
        else:
            eligible[platform] = report
    for platform in expected:
        if platform not in eligible and platform not in excluded:
            excluded[platform] = 'MISSING_REPORT'

    def contribution(platform, key):
        if platform in excluded:
            return None, excluded[platform]
        metric = eligible[platform].get('metrics', {}).get(key)
        if not isinstance(metric, dict):
            return None, 'MISSING_METRIC'
        if metric.get('definition') != DEFINITIONS[key]:
            return None, 'INCOMPATIBLE_DEFINITION'
        if metric.get('quality') not in {'COMPLETE', 'PARTIAL'}:
            return None, metric.get('quality') or 'UNAVAILABLE'
        if type(metric.get('value')) is not int or metric['value'] < 0:
            return None, 'INVALID_VALUE'
        return metric, None

    def merged(key, *, average=False):
        covered, missing, partial, values = [], [], [], []
        for platform in expected:
            keys = ('paid_sales_fen', 'paid_order_count') if average else (key,)
            parts = [contribution(platform, k) for k in keys]
            reason = next((reason for _, reason in parts if reason), None)
            if reason:
                missing.append({'platform': platform, 'reason': reason})
                continue
            covered.append(platform)
            values.append([m['value'] for m, _ in parts])
            partial_metrics = [m for m, _ in parts if m['quality'] == 'PARTIAL']
            if partial_metrics:
                partial.append({'platform': platform, 'reason': '; '.join(dict.fromkeys(m.get('reason') or 'PARTIAL_COVERAGE' for m in partial_metrics))})
        value = None
        if values:
            if average:
                sales, orders = (sum(v[i] for v in values) for i in (0, 1))
                if orders:
                    value = str((Decimal(sales) / 100 / orders).quantize(Decimal('.01'), rounding=ROUND_HALF_UP))
            else:
                value = sum(v[0] for v in values)
        quality = 'UNAVAILABLE' if not covered else 'PARTIAL' if missing or partial else 'COMPLETE'
        return dict(value=value, quality=quality, definition=DEFINITIONS[key],
                    covered_platforms=covered, excluded_platforms=missing, partial_platforms=partial)

    metrics = {key: merged(key, average=key == 'average_paid_order_amount_yuan') for key in DEFINITIONS}
    for key in ('refund_amount', 'settled_income', 'net_profit'):
        metrics[key] = dict(value=None, quality='NOT_IN_SCOPE', reason='未纳入当前统一口径')
    return dict(platform='ALL', business_date=business_date, mode=mode, currency='CNY', metrics=metrics,
                platform_breakdown=[deepcopy(eligible[p]) for p in expected if p in eligible],
                excluded_platforms=[{'platform': p, 'reason': reason} for p, reason in excluded.items()])
