import importlib
import json
from datetime import date, datetime

import pytest


def api():
    return importlib.import_module('app.taobao_shangou')


def snapshot(transport=None, **kwargs):
    module = api()
    c = module.fixture_context()
    return module.TaobaoConnector(transport or module.MockTransport(), **kwargs).fetch_snapshot(
        c['account_id'], c['poi_id'], date.fromisoformat(c['business_date']), datetime.fromisoformat(c['as_of']))


def test_official_products_and_bills_keep_their_distinct_business_scope():
    result = snapshot()
    assert result['platform'] == 'TAOBAO_SHANGOU_INSTORE'
    assert result['synthetic'] is True
    assert len(result['products']) == 3
    assert result['products'][0]['price_fen'] == 3980
    assert result['products'][0]['menu'][0]['groupItems'][0]['name'] == '招牌饭'
    assert result['products'][1]['menu'][0]['groupRule']['pickNum'] == 1
    assert all(p['pricing_supported'] is False and 'platform_sku_id' not in p for p in result['products'])
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert len(result['bills']) == 3
    assert {b['order_sub_type'] for b in result['bills']} == {'IN_STORE_TICKET_SETTLE', 'IN_STORE_TICKET_REFUND'}
    assert result['coverage']['bills']['quality'] == 'PARTIAL'
    assert result['orders'] == result['after_sales'] == result['verifications'] == []
    assert all(result['coverage'][key]['quality'] == 'UNAVAILABLE' for key in ('orders', 'after_sales', 'verifications'))
    assert result['coverage']['verifications']['count_quality'] == 'UNAVAILABLE'


def test_context_version_and_mock_readiness_are_explicit():
    c = api().fixture_context()
    assert c['dataset_version'] and c['contract_version']
    assert c['business_date'] == '2026-11-15'
    assert api().MockTransport().is_mock is True
    assert api().MockTransport().live_ready is False


def test_empty_store_does_not_invent_zero_paid_or_verified_metrics():
    from app.rules import calculate_daily
    result = snapshot(api().MockTransport('empty-store'))
    assert result['products'] == result['bills'] == []
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert all(m['value'] is None for m in calculate_daily(result, '2026-11-15')['metrics'].values())


def test_output_hashes_ticket_codes_and_drops_operator_and_unknown_fields():
    result = snapshot()
    text = json.dumps(result, ensure_ascii=False)
    assert 'MOCK-TICKET-' not in text and '演示验券员' not in text
    assert 'operateShopAccountName' not in text and 'SHOULD-NOT-LEAK' not in text
    assert all(len(b['ticket_digest']) == 64 for b in result['bills'])
    assert result['bills'][0]['ticket_digest'] == snapshot()['bills'][0]['ticket_digest']
    assert all('amount_fen' not in b for b in result['bills'])


def changed(endpoint, mutate):
    class Changed(api().MockTransport):
        def request(self, method, path, params, **kwargs):
            value = super().request(method, path, params, **kwargs)
            if path == endpoint:
                mutate(value, params)
            return value
    return Changed()


@pytest.mark.parametrize('mutate', [
    lambda p, _: p.update(error={'message': 'SHOULD-NOT-LEAK'}),
    lambda p, _: p['result'].update(total=True),
    lambda p, _: p['result'].pop('couponItemList'),
    lambda p, _: p['result'].update(couponItemList=[], total=3),
    lambda p, _: p['result'].update(total=1),
])
def test_invalid_product_pagination_cannot_become_successful_empty_store(mutate):
    from app.taobao_shangou.contracts import PRODUCTS_PATH
    result = snapshot(changed(PRODUCTS_PATH, mutate))
    assert result['products'] == []
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'
    assert 'SHOULD-NOT-LEAK' not in json.dumps(result)
    assert result['coverage']['bills']['quality'] == 'PARTIAL'


def test_duplicate_product_across_pages_is_unavailable():
    from app.taobao_shangou.contracts import PRODUCTS_PATH
    def mutate(payload, params):
        if params['request']['pageIndex'] == 2:
            payload['result']['couponItemList'][0]['itemId'] = 920001
    result = snapshot(changed(PRODUCTS_PATH, mutate))
    assert result['products'] == []
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'


def test_missing_menu_or_invalid_price_preserves_product_with_partial_quality():
    from app.taobao_shangou.contracts import PRODUCTS_PATH
    def mutate(payload, params):
        if params['request']['pageIndex'] == 1:
            payload['result']['couponItemList'][0].update(packageGroups={}, salePrice=True)
    result = snapshot(changed(PRODUCTS_PATH, mutate))
    assert result['products'][0]['menu'] == []
    assert result['products'][0]['price_fen'] is None
    assert result['coverage']['products']['quality'] == 'PARTIAL'


def test_unknown_bill_type_is_excluded_without_claiming_verified_or_refunded():
    from app.taobao_shangou.contracts import BILLS_PATH
    def mutate(payload, _):
        payload['result']['values'][0]['orderSubType'] = 'FUTURE'
    result = snapshot(changed(BILLS_PATH, mutate))
    assert len(result['bills']) == 1
    assert result['coverage']['bills']['excluded_record_count'] == 2
    assert result['verifications'] == result['after_sales'] == []


def test_transport_rejects_writes_wrong_binding_and_unofficial_parameters():
    from app.taobao_shangou.contracts import PRODUCTS_PATH, TaobaoError
    c = api().fixture_context()
    transport = api().MockTransport()
    params = {'request': {'shopId': int(c['poi_id']), 'pageIndex': 1, 'pageSize': 2}}
    for method, path, body, account in [
        ('GET', PRODUCTS_PATH, params, c['account_id']),
        ('POST', 'eleme.couponFulfill.verify', params, c['account_id']),
        ('POST', PRODUCTS_PATH, params, 'other'),
        ('POST', PRODUCTS_PATH, {'request': dict(params['request'], invented=True)}, c['account_id']),
        ('POST', PRODUCTS_PATH, {'request': dict(params['request'], pageSize=101)}, c['account_id']),
    ]:
        with pytest.raises(TaobaoError):
            transport.request(method, path, body, account_id=account, poi_id=c['poi_id'])


def test_request_budget_and_repeated_syncs_are_bounded_independently():
    result = snapshot(max_requests=1)
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'
    assert 'REQUEST_BUDGET' in result['coverage']['products']['reason']
    connector = api().TaobaoConnector(api().MockTransport(), max_requests=4)
    c = api().fixture_context()
    for _ in range(2):
        assert connector.fetch_snapshot(c['account_id'], c['poi_id'], c['business_date'], datetime.fromisoformat(c['as_of']))['coverage']['products']['quality'] == 'COMPLETE'


def test_wrapper_transport_needs_no_context_attribute():
    class Wrapper:
        is_mock = True
        def request(self, *args, **kwargs):
            return api().MockTransport().request(*args, **kwargs)
    assert snapshot(Wrapper())['coverage']['products']['quality'] == 'COMPLETE'


def test_deadline_failure_does_not_return_partial_pages_as_complete():
    ticks = iter([0, 0, 2, 3])
    result = snapshot(deadline_seconds=1, clock=lambda: next(ticks))
    assert result['products'] == result['bills'] == []
    assert all('DEADLINE' in result['coverage'][key]['reason'] for key in ('products', 'bills'))


def test_bill_failure_does_not_change_product_success_or_invent_refunds():
    from app.taobao_shangou.contracts import BILLS_PATH
    result = snapshot(changed(BILLS_PATH, lambda p, _: p['result'].update(count=False)))
    assert result['bills'] == []
    assert result['coverage']['bills']['quality'] == 'UNAVAILABLE'
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert result['coverage']['after_sales']['quality'] == 'UNAVAILABLE'


def test_wrong_shop_bill_is_excluded_from_bound_source():
    from app.taobao_shangou.contracts import BILLS_PATH
    def mutate(payload, _):
        for row in payload['result']['values']:
            row['shopId'] = 999999
    result = snapshot(changed(BILLS_PATH, mutate))
    assert result['bills'] == []
    assert result['coverage']['bills']['excluded_record_count'] == 3


def test_ticket_hash_is_scoped_to_account_and_instore_shop():
    from app.taobao_shangou.connector import _bill
    record = {'shopId': 1, 'ticketCode': 'SYNTHETIC', 'useTransId': 42, 'orderSubType': 'IN_STORE_TICKET_SETTLE'}
    first = _bill(record, 'account-a', '1')['ticket_digest']
    second = _bill(record, 'account-b', '1')['ticket_digest']
    third = _bill(dict(record, shopId=2), 'account-a', '2')['ticket_digest']
    assert len({first, second, third}) == 3


@pytest.mark.parametrize('bad_status', [{}, [], True])
def test_malformed_bill_status_cannot_crash_other_platform_work(bad_status):
    from app.taobao_shangou.contracts import BILLS_PATH
    def mutate(payload, _):
        payload['result']['values'][0]['orderSubType'] = bad_status
    result = snapshot(changed(BILLS_PATH, mutate))
    assert result['coverage']['products']['quality'] == 'COMPLETE'
    assert result['coverage']['bills']['excluded_record_count'] == 2


def test_fixtures_use_only_saved_official_parameter_and_response_field_paths():
    from app.taobao_shangou.contracts import CONTRACT_DIR
    methods = {m['method']: m for m in json.loads((CONTRACT_DIR / 'official-fields.json').read_text(encoding='utf-8'))['methods']}
    def paths(value, prefix=''):
        if isinstance(value, list):
            for row in value:
                yield from paths(row, prefix)
        elif isinstance(value, dict):
            for key, child in value.items():
                path = prefix + '.' + key if prefix else key
                yield path
                yield from paths(child, path)
    for fixture_file in (CONTRACT_DIR / 'fixtures').glob('*.json'):
        fixture = json.loads(fixture_file.read_text(encoding='utf-8'))
        for endpoint, method_name in [('products', 'eleme.couponProduct.queryCouponItemByPage'), ('bills', 'eleme.couponBill.pageQueryInStoreBill')]:
            method = methods[method_name]
            parameter_paths = {p['path'] for p in method['parameters']}
            response_paths = {p['path'] for p in method['response']}
            for page in fixture[endpoint]:
                assert set(paths(page['params'])) <= parameter_paths
                assert set(paths(page['response']['result'], 'response')) <= response_paths
