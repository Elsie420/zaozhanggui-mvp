from copy import deepcopy

import pytest

from app.platforms.fusion import DEFINITIONS, aggregate_reports


DAY = '2026-11-15'
PLATFORMS = ['DOUYIN_LIFE', 'MEITUAN_CATERING']


def report(platform, sales=10000, orders=1):
    values = dict(paid_sales_fen=sales, paid_order_count=orders,
                  effective_verification_count=2, effective_verification_amount_fen=8000,
                  successful_after_sale_order_count=1)
    return dict(platform=platform, source_scope_id=platform + '-source', id=platform + '-report',
                business_date=DAY, mode='MOCK', currency='CNY', as_of='2026-11-16T08:30:00+08:00',
                metrics={k: dict(value=v, quality='COMPLETE', definition=DEFINITIONS[k]) for k, v in values.items()})


def fuse(reports, **kwargs):
    return aggregate_reports(reports, business_date=DAY, mode='MOCK', expected_platforms=PLATFORMS, **kwargs)


def test_default_all_sums_facts_and_recalculates_weighted_average_without_mutating_inputs():
    inputs = [report(PLATFORMS[0]), report(PLATFORMS[1], sales=90000, orders=3)]
    original = deepcopy(inputs)
    result = fuse(inputs)
    assert result['platform'] == 'ALL'
    assert result['metrics']['paid_sales_fen']['value'] == 100000
    assert result['metrics']['paid_order_count']['value'] == 4
    assert result['metrics']['average_paid_order_amount_yuan']['value'] == '250.00'
    assert result['metrics']['effective_verification_count']['value'] == 4
    assert result['metrics']['effective_verification_amount_fen']['value'] == 16000
    assert result['metrics']['successful_after_sale_order_count']['value'] == 2
    assert all(m['quality'] == 'COMPLETE' for m in result['metrics'].values() if m['quality'] != 'NOT_IN_SCOPE')
    assert result['platform_breakdown'][0]['source_scope_id'] == inputs[0]['source_scope_id']
    assert result['platform_breakdown'][0]['as_of'] == inputs[0]['as_of']
    assert inputs == original


def test_missing_platform_is_partial_and_lists_missing_contribution():
    metric = fuse([report(PLATFORMS[0], sales=31600)])['metrics']['paid_sales_fen']
    assert metric['value'] == 31600
    assert metric['quality'] == 'PARTIAL'
    assert metric['covered_platforms'] == [PLATFORMS[0]]
    assert metric['excluded_platforms'] == [{'platform': PLATFORMS[1], 'reason': 'MISSING_REPORT'}]


@pytest.mark.parametrize('bad', [None, True, -1, 1.5, '100'])
def test_invalid_integer_fact_cannot_contribute(bad):
    item = report(PLATFORMS[1], sales=bad)
    metric = fuse([report(PLATFORMS[0]), item])['metrics']['paid_sales_fen']
    assert metric['value'] == 10000
    assert metric['quality'] == 'PARTIAL'
    assert metric['excluded_platforms'][0]['reason'] == 'INVALID_VALUE'


@pytest.mark.parametrize('change,reason', [
    ({'definition': 'settlement.v1'}, 'INCOMPATIBLE_DEFINITION'),
    ({'quality': 'UNAVAILABLE', 'value': None}, 'UNAVAILABLE'),
    ({'quality': 'NOT_IN_SCOPE'}, 'NOT_IN_SCOPE'),
])
def test_incompatible_or_unavailable_metrics_do_not_turn_into_zero(change, reason):
    item = report(PLATFORMS[1])
    item['metrics']['paid_sales_fen'].update(change)
    result = fuse([report(PLATFORMS[0]), item])
    assert result['metrics']['paid_sales_fen']['value'] == 10000
    assert result['metrics']['paid_sales_fen']['excluded_platforms'][0]['reason'] == reason
    # The numerator and denominator must cover exactly the same platforms.
    avg = result['metrics']['average_paid_order_amount_yuan']
    assert avg['value'] == '100.00'
    assert avg['covered_platforms'] == [PLATFORMS[0]]


def test_partial_contribution_keeps_quality_and_reason():
    item = report(PLATFORMS[1])
    item['metrics']['effective_verification_count'].update(quality='PARTIAL', reason='撤销未验收')
    metric = fuse([report(PLATFORMS[0]), item])['metrics']['effective_verification_count']
    assert metric['value'] == 4
    assert metric['quality'] == 'PARTIAL'
    assert metric['partial_platforms'] == [{'platform': PLATFORMS[1], 'reason': '撤销未验收'}]


def test_no_contribution_is_null_not_zero_and_out_of_scope_stays_explicit():
    result = fuse([])
    assert result['metrics']['paid_sales_fen']['value'] is None
    assert result['metrics']['paid_sales_fen']['quality'] == 'UNAVAILABLE'
    assert result['metrics']['refund_amount']['quality'] == 'NOT_IN_SCOPE'


def test_average_requires_both_facts_from_the_same_platform():
    a, b = report(PLATFORMS[0]), report(PLATFORMS[1])
    a['metrics'].pop('paid_order_count')
    b['metrics'].pop('paid_sales_fen')
    result = fuse([a, b])['metrics']
    assert result['paid_sales_fen']['value'] == 10000
    assert result['paid_order_count']['value'] == 1
    assert result['average_paid_order_amount_yuan']['value'] is None
    assert result['average_paid_order_amount_yuan']['quality'] == 'UNAVAILABLE'


def test_platform_watermarks_remain_separate():
    a, b = report(PLATFORMS[0]), report(PLATFORMS[1])
    b['as_of'] = '2026-11-16T09:30:00+08:00'
    result = fuse([a, b])
    assert [r['as_of'] for r in result['platform_breakdown']] == [a['as_of'], b['as_of']]
    assert 'as_of' not in result


def test_empty_complete_sources_have_zero_counts_and_null_average():
    result = fuse([report(p, 0, 0) for p in PLATFORMS])
    assert result['metrics']['paid_sales_fen']['value'] == 0
    assert result['metrics']['average_paid_order_amount_yuan']['value'] is None
    assert result['metrics']['average_paid_order_amount_yuan']['quality'] == 'COMPLETE'


def test_average_rounds_half_up_to_two_decimal_yuan():
    result = aggregate_reports([report(PLATFORMS[0], 1, 2)], business_date=DAY, mode='MOCK', expected_platforms=[PLATFORMS[0]])
    assert result['metrics']['average_paid_order_amount_yuan']['value'] == '0.01'


@pytest.mark.parametrize('field,value,reason', [
    ('business_date', '2026-11-14', 'BUSINESS_DATE_MISMATCH'),
    ('mode', 'LIVE', 'MODE_MISMATCH'),
    ('currency', 'USD', 'CURRENCY_MISMATCH'),
])
def test_ineligible_reports_are_explicitly_excluded(field, value, reason):
    item = report(PLATFORMS[1])
    item[field] = value
    result = fuse([report(PLATFORMS[0]), item])
    assert result['metrics']['paid_sales_fen']['value'] == 10000
    assert result['excluded_platforms'] == [{'platform': PLATFORMS[1], 'reason': reason}]
    assert len(result['platform_breakdown']) == 1


def test_repeated_platform_is_rejected_instead_of_double_counting_history():
    with pytest.raises(ValueError, match='duplicate platform'):
        fuse([report(PLATFORMS[0]), report(PLATFORMS[0])])


def test_single_platform_filter_does_not_include_unrequested_platform():
    result = aggregate_reports([report(p) for p in PLATFORMS], business_date=DAY, mode='MOCK', expected_platforms=[PLATFORMS[0]])
    assert result['metrics']['paid_sales_fen']['value'] == 10000
    assert result['excluded_platforms'][0]['reason'] == 'PLATFORM_NOT_REQUESTED'


@pytest.mark.parametrize('kwargs', [dict(mode='OTHER'), dict(business_date='yesterday'), dict(expected_platforms=[]), dict(expected_platforms=PLATFORMS * 2)])
def test_invalid_query_context_is_rejected(kwargs):
    args = dict(business_date=DAY, mode='MOCK', expected_platforms=PLATFORMS)
    args.update(kwargs)
    with pytest.raises(ValueError):
        aggregate_reports([], **args)
