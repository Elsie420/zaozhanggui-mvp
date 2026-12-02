import json
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path

import pytest

from app.douyin import DouyinConnector, MockTransport, fixture_context
from app.rules import calculate_daily, calculate_package, validate_draft


def daily(scenario='normal'):
    c = fixture_context()
    snapshot = DouyinConnector(MockTransport(scenario), sleeper=lambda _: None).fetch_snapshot(c['account_id'], c['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))
    return calculate_daily(snapshot, date.fromisoformat(c['business_date']))


def test_official_format_samples_produce_exact_business_totals():
    expected_path = Path(__file__).resolve().parents[2] / 'docs/contracts/douyin/expected-results.json'
    assert json.loads(expected_path.read_text(encoding='utf-8'))
    report = daily()
    metrics = report['metrics']
    assert metrics['paid_sales_fen']['value'] == 31600
    assert metrics['paid_order_count']['value'] == 6
    assert metrics['average_paid_order_amount_yuan']['value'] == '52.67'
    assert metrics['effective_verification_count']['value'] == 3
    assert metrics['effective_verification_amount_fen']['value'] == 21400
    assert metrics['successful_after_sale_order_count']['value'] == 2
    assert metrics['refund_amount'] == {'value': None, 'quality': 'NOT_IN_SCOPE', 'reason': '退款金额未纳入本版口径'}
    assert report['quality'] == 'COMPLETE'


def test_empty_store_zero_and_failures_null_are_distinct():
    empty = daily('empty-store')['metrics']
    failed = daily('error-no-app-scope')['metrics']
    assert empty['paid_sales_fen'] == {'value': 0, 'quality': 'COMPLETE', 'evidence_refs': empty['paid_sales_fen']['evidence_refs']}
    assert empty['average_paid_order_amount_yuan']['value'] is None
    assert failed['paid_sales_fen']['value'] is None
    assert failed['paid_sales_fen']['quality'] == 'UNAVAILABLE'
    assert failed['effective_verification_count']['value'] == 3


@pytest.mark.parametrize('scenario', ['missing-optional-field', 'forward-compatible-enum'])
def test_same_qualified_cohort_used_for_sales_and_order_count(scenario):
    report = daily(scenario)
    assert report['quality'] == 'PARTIAL'
    assert report['metrics']['paid_sales_fen']['quality'] == 'PARTIAL'
    assert report['metrics']['paid_order_count']['quality'] == 'PARTIAL'
    assert report['metrics']['paid_sales_fen']['value'] == 0
    assert report['metrics']['paid_order_count']['value'] == 0


def test_duplicate_orders_and_verification_latest_observation_not_verify_time():
    c = fixture_context()
    snapshot = DouyinConnector(MockTransport()).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    snapshot['orders'] += deepcopy(snapshot['orders'])
    changed = deepcopy(snapshot['verifications'][0])
    changed.update(effective_status='CANCELED', status_raw=2)
    snapshot['verifications'].append(changed)
    report = calculate_daily(snapshot, date(2026, 11, 15))
    assert report['metrics']['paid_order_count']['value'] == 6
    assert report['metrics']['effective_verification_count']['value'] == 2
    assert report['metrics']['effective_verification_amount_fen']['value'] == 17600


def test_package_recommendation_uses_server_side_quantity_times_unit_cost():
    calculation = calculate_package([{'name': '饭', 'quantity': 2, 'unit_ingredient_cost_fen': 1000, 'total_cost_fen': 1}], 200, 3800, 4500)
    assert calculation['total_cost_fen'] == 2200
    assert calculation['current_margin_percent'] == '42.11'
    assert calculation['minimum_price_fen'] == 4000
    assert calculation['recommended_price_fen'] == 4000
    assert calculation['recommended_margin_percent'] == '45.00'
    assert validate_draft(3999, calculation)['valid'] is False
    assert validate_draft(4000, calculation) == {'valid': True, 'errors': []}


def test_target_met_has_no_forced_price_proposal():
    calculation = calculate_package([{'quantity': 1, 'unit_ingredient_cost_fen': 4200}], 200, 8800, 4500)
    assert calculation['total_cost_fen'] == 4400
    assert calculation['current_margin_percent'] == '50.00'
    assert calculation['recommended_price_fen'] is None
    assert calculation['recommended_margin_percent'] is None


def test_minimum_price_rounds_up_to_fen_then_recommendation_to_yuan():
    calculation = calculate_package([{'quantity': 1, 'unit_ingredient_cost_fen': 2201}], 0, 3800, 4500)
    assert calculation['minimum_price_fen'] == 4002
    assert calculation['recommended_price_fen'] == 4100


def test_zero_cost_still_requires_a_positive_confirmable_price():
    calculation = calculate_package([{'quantity': 1, 'unit_ingredient_cost_fen': 0}], 0, 100, 0)
    assert calculation['minimum_price_fen'] == 1
    assert calculation['current_margin_percent'] == '100.00'
    assert calculation['recommended_price_fen'] is None
    assert validate_draft(0, calculation)['valid'] is False
    assert validate_draft(1, calculation)['valid'] is True


def test_missing_or_unknown_data_is_partial_even_if_external_coverage_says_complete():
    snapshot = {'orders': [{'platform_order_id': 'x', 'status_raw': 987654, 'paid_at': '2026-11-15T12:00:00+08:00', 'paid_amount_fen': 100}],
                'coverage': {'orders': {'quality': 'COMPLETE'}}}
    report = calculate_daily(snapshot, date(2026, 11, 15))
    assert report['metrics']['paid_sales_fen']['quality'] == 'PARTIAL'
    assert report['metrics']['paid_order_count']['value'] == 0


def test_verified_record_without_amount_still_counts_as_a_verified_coupon():
    c = fixture_context()
    snapshot = DouyinConnector(MockTransport()).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    snapshot['verifications'][0].update(amount_fen=None, issues=['missing_verify_amount'])
    snapshot['coverage']['verifications'].update(quality='PARTIAL', reason='missing_verify_amount')
    report = calculate_daily(snapshot, date(2026, 11, 15))
    assert report['metrics']['effective_verification_count']['value'] == 3
    assert report['metrics']['effective_verification_count']['quality'] == 'COMPLETE'
    assert report['metrics']['effective_verification_amount_fen']['value'] == 17600
    assert report['metrics']['effective_verification_amount_fen']['quality'] == 'PARTIAL'


@pytest.mark.parametrize('contents,packaging,price,target', [
    ([], 0, 100, 4500), ([{'quantity': 0, 'unit_ingredient_cost_fen': 1}], 0, 100, 4500),
    ([{'quantity': 1, 'unit_ingredient_cost_fen': -1}], 0, 100, 4500),
    ([{'quantity': 1}], 0, 100, 4500),
    ([{'quantity': 1, 'unit_ingredient_cost_fen': 1}], -1, 100, 4500),
    ([{'quantity': 1, 'unit_ingredient_cost_fen': 1}], 0, 0, 4500),
    ([{'quantity': 1, 'unit_ingredient_cost_fen': 1}], 0, 100, 10000),
    ([{'quantity': True, 'unit_ingredient_cost_fen': 1}], 0, 100, 4500),
])
def test_invalid_or_incomplete_cost_input_cannot_make_feasible_proposal(contents, packaging, price, target):
    with pytest.raises(ValueError):
        calculate_package(contents, packaging, price, target)
