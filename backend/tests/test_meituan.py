import json
from datetime import date, datetime

import pytest

from app.meituan import MeituanConnector, MockTransport, fixture_context
from app.meituan.contracts import PRODUCTS_PATH, VERIFICATIONS_PATH, MeituanError
from app.platforms.fusion import DEFINITIONS, aggregate_reports
from app.rules import calculate_daily


def snapshot(transport=None, **kwargs):
    c = fixture_context()
    return MeituanConnector(transport or MockTransport(), **kwargs).fetch_snapshot(
        c['account_id'], c['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))


class ChangedResponse(MockTransport):
    def __init__(self, endpoint, change):
        super().__init__()
        self.endpoint, self.change = endpoint, change

    def request(self, method, path, biz, **kwargs):
        result = super().request(method, path, biz, **kwargs)
        if path == self.endpoint:
            self.change(result, biz)
        return result


def test_official_shape_mock_parses_both_pages_without_inventing_skus_or_amounts():
    result = snapshot()
    assert result['platform'] == 'MEITUAN_CATERING'
    assert result['synthetic'] is True
    assert len(result['products']) == 3
    assert all('platform_sku_id' not in p for p in result['products'])
    assert result['products'][0]['platform_product_id'] == '910001'
    assert result['products'][0]['price_fen'] == 3800
    assert result['products'][1]['pricing_supported'] is False
    assert result['products'][2]['pricing_supported'] is False
    assert result['products'][1]['menu'][0][0]['choiceNum'] == '1'
    assert len(result['verifications']) == 2
    assert all(v['effective_status'] == 'VERIFIED' and v['amount_fen'] is None for v in result['verifications'])
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert result['coverage']['verifications']['count_quality'] == 'PARTIAL'
    assert result['coverage']['verifications']['quality'] == 'UNAVAILABLE'
    assert result['coverage']['orders']['quality'] == 'UNAVAILABLE'
    assert result['coverage']['after_sales']['quality'] == 'UNAVAILABLE'
    daily = calculate_daily(result, '2026-11-15')['metrics']
    assert daily['effective_verification_count']['value'] == 2
    assert daily['effective_verification_amount_fen']['value'] is None
    assert daily['paid_sales_fen']['value'] is None
    assert daily['successful_after_sale_order_count']['value'] is None


def test_mock_never_claims_live_readiness_and_rejects_unbound_context():
    c = fixture_context()
    transport = MockTransport()
    assert transport.is_mock is True and transport.live_ready is False
    with pytest.raises(MeituanError, match='BINDING_MISMATCH'):
        transport.request('POST', PRODUCTS_PATH, {'offset': 0, 'limit': 100}, account_id='other', poi_id=c['poi_id'])


def test_empty_store_zero_observed_verifications_is_distinct_from_unavailable_payments():
    daily = calculate_daily(snapshot(MockTransport('empty-store')), '2026-11-15')['metrics']
    assert daily['effective_verification_count']['value'] == 0
    assert daily['effective_verification_count']['quality'] == 'PARTIAL'
    assert daily['paid_order_count']['value'] is None
    assert daily['paid_order_count']['quality'] == 'UNAVAILABLE'


def test_output_contains_no_redeemable_coupon_or_verifying_account():
    result = snapshot()
    rendered = json.dumps(result, ensure_ascii=False)
    assert 'MOCK-COUPON-' not in rendered
    assert 'verifyAcct' not in rendered
    assert '演示验券员' not in rendered
    assert all(len(v['platform_verify_id']) == 64 for v in result['verifications'])
    assert [v['platform_verify_id'] for v in result['verifications']] == [v['platform_verify_id'] for v in snapshot()['verifications']]


def test_can_cancel_flag_does_not_mean_already_cancelled_and_cross_day_is_excluded():
    result = snapshot()
    assert {v['can_cancel'] for v in result['verifications']} == {True, False}
    assert all(v['verified_at'].startswith('2026-11-15') for v in result['verifications'])


def test_duplicate_coupon_does_not_count_twice():
    def duplicate(payload, biz):
        if biz['offset'] == 0:
            payload['data']['couponCodes'][1] = dict(payload['data']['couponCodes'][0])
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, duplicate))
    assert len(result['verifications']) == 1


def test_conflicting_same_coupon_observations_are_excluded_without_guessing_latest():
    def conflict(payload, biz):
        if biz['offset'] == 2:
            payload['data']['couponCodes'][0].update(couponCode='MOCK-COUPON-001', couponStatusDesc='已退款')
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, conflict))
    assert len(result['verifications']) == 1
    assert result['coverage']['verifications']['excluded_record_count'] == 1


@pytest.mark.parametrize('value', [[], {}, None, 123])
def test_malformed_coupon_status_does_not_crash_other_platform_work(value):
    def mutate(payload, biz):
        if biz['offset'] == 0:
            payload['data']['couponCodes'][0]['couponStatusDesc'] = value
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, mutate))
    assert len(result['verifications']) == 1
    assert result['coverage']['verifications']['excluded_record_count'] == 1


def test_coupon_identity_is_bound_to_account_and_poi():
    c = fixture_context()
    transport = MockTransport()
    transport.context['poi_id'] = 'MOCK-MT-POI-002'
    other = MeituanConnector(transport).fetch_snapshot(c['account_id'], transport.context['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))
    assert {v['platform_verify_id'] for v in snapshot()['verifications']}.isdisjoint({v['platform_verify_id'] for v in other['verifications']})


def test_malformed_menu_preserves_product_but_downgrades_coverage():
    def mutate(payload, biz):
        if biz['offset'] == 0:
            payload['data']['dealInfos'][0]['dealMenu'] = '{invalid'
    result = snapshot(ChangedResponse(PRODUCTS_PATH, mutate))
    assert len(result['products']) == 3
    assert result['products'][0]['menu'] == []
    assert result['coverage']['products']['quality'] == 'PARTIAL'


def test_no_interpretable_coupon_records_is_unavailable_instead_of_zero():
    def mutate(payload, biz):
        for record in payload['data']['couponCodes']:
            record.pop('couponStatusDesc', None)
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, mutate))
    assert result['coverage']['verifications']['count_quality'] == 'UNAVAILABLE'
    metric = calculate_daily(result, '2026-11-15')['metrics']['effective_verification_count']
    assert metric['value'] is None


def test_invalid_product_flag_objects_cannot_escape_in_normalized_output():
    def mutate(payload, biz):
        if biz['offset'] == 0:
            payload['data']['dealInfos'][0].update(isVoucher={'private': 'SHOULD-NOT-LEAK'}, isHide=[], saleStatus={})
    result = snapshot(ChangedResponse(PRODUCTS_PATH, mutate))
    assert 'SHOULD-NOT-LEAK' not in json.dumps(result)
    assert result['products'][0]['is_voucher'] is None
    assert result['products'][0]['hidden'] is None
    assert result['products'][0]['status_raw'] is None


def test_repeated_product_page_is_not_successful_coverage():
    def mutate(payload, biz):
        if biz['offset'] == 2:
            payload['data']['dealInfos'][0]['dealId'] = 910001
    result = snapshot(ChangedResponse(PRODUCTS_PATH, mutate))
    assert result['products'] == []
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'


@pytest.mark.parametrize('change', [
    lambda p, _: p.update(code='OP_NO_AUTH', msg='包含未知敏感字段的上游消息'),
    lambda p, _: p['data'].pop('couponCodes'),
    lambda p, _: p['data'].update(couponCodes={}),
    lambda p, _: p['data'].update(total=True),
    lambda p, b: p['data'].update(total=99 if b['offset'] else 5),
    lambda p, _: p['data'].update(couponCodes=[], total=5),
    lambda p, _: p['data'].update(total=1),
])
def test_error_or_invalid_pagination_never_becomes_successful_empty_store(change):
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, change))
    assert result['coverage']['verifications']['count_quality'] == 'UNAVAILABLE'
    assert result['coverage']['verifications']['reason']
    assert result['verifications'] == []
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert '敏感' not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize('change', [
    lambda p, _: p['data'].pop('hasMore'),
    lambda p, _: p['data'].update(hasMore='false'),
    lambda p, _: p['data'].pop('dealInfos'),
    lambda p, _: p['data'].update(dealInfos=[], hasMore=True),
])
def test_incomplete_product_pages_are_unavailable(change):
    result = snapshot(ChangedResponse(PRODUCTS_PATH, change))
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'
    assert result['products'] == []


@pytest.mark.parametrize('change', [
    lambda c: c.update(couponStatusDesc='未来未知状态'),
    lambda c: c.pop('couponCode'),
    lambda c: c.pop('couponUseTime'),
    lambda c: c.update(couponUseTime='不是日期'),
    lambda c: c.update(couponCancelStatus=9),
])
def test_unknown_or_incomplete_coupon_is_excluded_with_quality_reason(change):
    def mutate(payload, biz):
        if biz['offset'] == 0:
            change(payload['data']['couponCodes'][0])
    result = snapshot(ChangedResponse(VERIFICATIONS_PATH, mutate))
    assert len(result['verifications']) == 1
    assert result['coverage']['verifications']['count_quality'] == 'PARTIAL'
    assert result['coverage']['verifications']['excluded_record_count'] == 1


@pytest.mark.parametrize('method,path,biz', [
    ('GET', PRODUCTS_PATH, {'offset': 0, 'limit': 100}),
    ('POST', '/tuangou/coupon/verify', {'offset': 0, 'limit': 100}),
    ('POST', PRODUCTS_PATH, {'offset': -1, 'limit': 100}),
    ('POST', PRODUCTS_PATH, {'offset': 0, 'limit': 101}),
    ('POST', VERIFICATIONS_PATH, {'offset': 0, 'limit': 201, 'date': '2026-11-15'}),
    ('POST', VERIFICATIONS_PATH, {'offset': 0, 'limit': 200, 'date': 'yesterday'}),
    ('POST', PRODUCTS_PATH, {'offset': 0, 'limit': 100, 'poi_id': 'invented'}),
])
def test_transport_enforces_read_only_post_and_official_biz_parameter_whitelist(method, path, biz):
    c = fixture_context()
    with pytest.raises(MeituanError):
        MockTransport().request(method, path, biz, account_id=c['account_id'], poi_id=c['poi_id'])


def test_request_budget_and_deadline_are_explicit_failures():
    result = snapshot(max_requests=1)
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'
    assert 'REQUEST_BUDGET' in result['coverage']['products']['reason']
    ticks = iter([0, 10, 20, 30, 40, 50])
    result = snapshot(deadline_seconds=1, clock=lambda: next(ticks))
    assert result['coverage']['verifications']['count_quality'] == 'UNAVAILABLE'
    assert 'DEADLINE' in result['coverage']['products']['reason']


def test_independent_syncs_do_not_share_request_budget():
    connector = MeituanConnector(MockTransport(), max_requests=5)
    c = fixture_context()
    for _ in range(2):
        result = connector.fetch_snapshot(c['account_id'], c['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))
        assert result['coverage']['products']['quality'] == 'COMPLETE'


def test_meituan_observed_counts_join_douyin_without_fake_payment_total():
    from app.douyin import DouyinConnector, MockTransport as DouyinMock, fixture_context as douyin_context
    c = douyin_context()
    douyin = DouyinConnector(DouyinMock()).fetch_snapshot(c['account_id'], c['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))
    reports = []
    for platform, raw in [('DOUYIN_LIFE', douyin), ('MEITUAN_CATERING', snapshot())]:
        metrics = calculate_daily(raw, c['business_date'])['metrics']
        for key, definition in DEFINITIONS.items():
            metrics[key]['definition'] = definition
        reports.append(dict(platform=platform, source_scope_id=platform, id=platform,
                            business_date=c['business_date'], mode='MOCK', currency='CNY', as_of=c['as_of'], metrics=metrics))
    result = aggregate_reports(reports, business_date=c['business_date'], mode='MOCK', expected_platforms=['DOUYIN_LIFE', 'MEITUAN_CATERING'])
    assert result['metrics']['effective_verification_count']['value'] == 5
    assert result['metrics']['effective_verification_count']['quality'] == 'PARTIAL'
    assert result['metrics']['paid_sales_fen']['value'] == 31600
    assert result['metrics']['paid_sales_fen']['quality'] == 'PARTIAL'
