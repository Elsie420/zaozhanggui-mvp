import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import pytest

from app.douyin import (
    CONTRACT_VERSION, DouyinConnector, DouyinError, HttpTransport,
    MockTransport, TokenCache, TransportResponse, fixture_context,
)

CONTRACT = Path(__file__).resolve().parents[2] / 'docs/contracts/douyin'
MANIFEST = json.loads((CONTRACT / 'manifest.json').read_text(encoding='utf-8'))


def snapshot(scenario='normal', **kwargs):
    context = fixture_context()
    return DouyinConnector(MockTransport(scenario), sleeper=lambda _: None, **kwargs).fetch_snapshot(
        context['mock_account_id'], context['mock_poi_id'],
        date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']),
    )


@pytest.mark.parametrize('case', MANIFEST['cases'], ids=lambda c: c['id'])
def test_manifest_requests_preserve_exact_official_responses(case):
    transport = MockTransport(case['scenario'])
    request = case['request']
    if 'transport_error' in case:
        with pytest.raises(DouyinError, match='READ_TIMEOUT'):
            transport.request(request['method'], request['path'], request['query'])
    else:
        response = transport.request(request['method'], request['path'], request['query'])
        assert response.status == case['response_http_status']
        assert json.loads(response.body) == json.loads((CONTRACT / case['response_file']).read_text(encoding='utf-8'))


def test_snapshot_finishes_all_pages_and_preserves_large_string_ids():
    result = snapshot()
    assert CONTRACT_VERSION == MANIFEST['fixture_version']
    assert len(result['products']) == 2
    assert len(result['orders']) == 8
    assert len(result['verifications']) == 4
    assert len(result['after_sales']) == 3
    assert all(c['quality'] == 'COMPLETE' for c in result['coverage'].values())
    assert result['coverage']['verifications']['pages'] == 3
    assert result['products'][1]['platform_sku_id'] is None
    assert result['products'][1]['reference_price_fen'] is None
    assert all(isinstance(o['platform_order_id'], str) for o in result['orders'])
    assert all(e['query']['account_id'] == MANIFEST['mock_account_id'] for e in result['evidence'])


def test_mock_dynamic_query_filters_and_paginates_without_network(monkeypatch):
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: pytest.fail('Mock used network'))
    request = MANIFEST['cases'][3]['request']
    query = dict(request['query'], page_size=2, page_num=2)
    response = MockTransport().request('GET', request['path'], query).json()
    assert response['data']['page']['total'] == 8
    assert [o['order_id'] for o in response['data']['orders']] == ['900000000001003', '900000000001004']
    query.update(page_num=1, update_order_start_time=1794751201)
    assert MockTransport().request('GET', request['path'], query).json()['data']['orders'] == []


@pytest.mark.parametrize('changes', [
    {'method': 'POST'}, {'path': 'https://evil.invalid/'},
    {'query': {'account_id': 'other'}},
    {'query': {'page_size': 101}}, {'query': {'unknown': 'x'}},
    {'query': {'update_order_start_time': 1794789001}},
])
def test_mock_rejects_unknown_or_out_of_scope_requests(changes):
    original = MANIFEST['cases'][3]['request']
    request = {**original, **changes}
    if 'query' in changes:
        request['query'] = {**original['query'], **changes['query']}
    with pytest.raises(DouyinError):
        MockTransport().request(**request)


@pytest.mark.parametrize('scenario,quality', [
    ('empty-store', 'COMPLETE'), ('missing-optional-field', 'PARTIAL'),
    ('forward-compatible-enum', 'PARTIAL'), ('forward-compatible-field', 'COMPLETE'),
    ('error-no-app-scope', 'UNAVAILABLE'), ('error-no-merchant-auth', 'UNAVAILABLE'),
    ('error-token-expired', 'UNAVAILABLE'), ('error-rate-limit', 'UNAVAILABLE'),
    ('network-timeout', 'UNAVAILABLE'),
])
def test_scenario_quality_never_converts_failure_to_empty_success(scenario, quality):
    result = snapshot(scenario)
    assert result['coverage']['orders']['quality'] == quality
    assert result['coverage']['verifications']['quality'] == 'COMPLETE'
    if scenario == 'empty-store':
        assert all(result[k] == [] for k in ('products', 'orders', 'verifications', 'after_sales'))
    if scenario == 'missing-optional-field':
        assert result['orders'][0]['paid_amount_fen'] is None
    if scenario == 'forward-compatible-enum':
        assert result['orders'][0]['status_raw'] == 987654
    if scenario == 'forward-compatible-field':
        assert result['orders'][0]['raw']['future_optional_field'] == {'version': 2}


def test_error_isolation_can_target_a_specific_endpoint():
    transport = MockTransport('normal', endpoint_faults={'verifications': 'error-no-app-scope'})
    context = fixture_context()
    result = DouyinConnector(transport).fetch_snapshot(context['account_id'], context['poi_id'], date(2026, 11, 15), datetime.fromisoformat(context['as_of']))
    assert result['coverage']['orders']['quality'] == 'COMPLETE'
    assert result['coverage']['verifications']['quality'] == 'UNAVAILABLE'


@pytest.mark.parametrize('mutation', ['missing_list', 'missing_pagination', 'cursor_loop', 'base_error', 'extra_error'])
def test_invalid_success_pages_cannot_become_complete(mutation):
    class Broken(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            response = super().request(method, path, query, body, deadline)
            if 'product/online' in path:
                payload = response.json()
                if mutation == 'missing_list':
                    payload['data'].pop('products')
                elif mutation == 'missing_pagination':
                    payload['data'].pop('has_more')
                elif mutation == 'cursor_loop':
                    payload['data'].update(has_more=True, next_cursor='repeat')
                elif mutation == 'base_error':
                    payload['BaseResp']['StatusCode'] = 2190004
                else:
                    payload['extra']['sub_error_code'] = 2190004
                return TransportResponse(200, {}, json.dumps(payload).encode())
            return response

    context = fixture_context()
    result = DouyinConnector(Broken(), sleeper=lambda _: None).fetch_snapshot(context['account_id'], context['poi_id'], date(2026, 11, 15), datetime.fromisoformat(context['as_of']))
    assert result['coverage']['products']['quality'] != 'COMPLETE'


def test_scope_mismatch_blocks_every_metric():
    context = fixture_context()
    result = DouyinConnector(MockTransport()).fetch_snapshot(context['account_id'], 'wrong', date(2026, 11, 15), datetime.fromisoformat(context['as_of']))
    assert all(c['quality'] == 'UNAVAILABLE' for c in result['coverage'].values())


def test_token_cache_single_flight_and_refreshes_five_minutes_early():
    clock = [1000.0]
    calls = []

    def obtain():
        calls.append(1)
        return {'access_token': f'token-{len(calls)}', 'expires_in': 3600}

    cache = TokenCache(obtain, clock=lambda: clock[0])
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert set(executor.map(lambda _: cache.get(), range(20))) == {'token-1'}
    assert len(calls) == 1
    clock[0] = 4300
    assert cache.get() == 'token-2'
    assert len(calls) == 2


def test_retry_budget_and_token_refresh_are_bounded():
    transport = MockTransport('error-token-expired')
    snapshot_transport = DouyinConnector(transport, sleeper=lambda _: None)
    context = fixture_context()
    result = snapshot_transport.fetch_snapshot(context['account_id'], context['poi_id'], date(2026, 11, 15), datetime.fromisoformat(context['as_of']))
    assert transport.token_refresh_count == 1
    assert result['coverage']['orders']['error_class'] == 'TOKEN_EXPIRED'
    assert sum('/trade/order/' in r['path'] for r in transport.requests) == 2


def test_http_is_fixed_host_read_only_and_never_claims_live_ready():
    transport = HttpTransport('key', 'secret')
    assert not transport.live_ready
    assert any('poi_ids' in b for b in transport.live_blockers)
    assert any('token' in b for b in transport.live_blockers)
    for method, path in [('POST', '/goodlife/v1/trade/order/query/'), ('GET', 'https://evil.invalid/'), ('GET', '/other/')]:
        with pytest.raises(DouyinError):
            transport.request(method, path, {})


def test_expired_deadline_prevents_calls():
    context = fixture_context()
    transport = MockTransport()
    result = DouyinConnector(transport, deadline_seconds=0).fetch_snapshot(context['account_id'], context['poi_id'], date(2026, 11, 15), datetime.fromisoformat(context['as_of']))
    assert transport.requests == []
    assert all(c['quality'] == 'UNAVAILABLE' for c in result['coverage'].values())


def test_only_documented_nonpayment_statuses_are_known():
    from app.douyin.normalize import normalize_order
    raw = json.loads((CONTRACT / 'fixtures/orders-page-1.json').read_text(encoding='utf-8'))['data']['orders'][0]
    for status in (0, 100, 101, 150):
        record = normalize_order({**raw, 'order_status': status, 'pay_time': None, 'pay_amount': None}, 'e', MANIFEST['mock_account_id'], {'900000000000201'})
        assert 'unsupported_order_status' not in record['issues']
    record = normalize_order({**raw, 'order_status': 400}, 'e', MANIFEST['mock_account_id'], {'900000000000201'})
    assert 'unsupported_order_status' in record['issues']


def test_oversized_pages_are_not_accepted_as_complete():
    class Oversized(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            response = super().request(method, path, query, body, deadline)
            if 'product/online' in path:
                payload = response.json()
                payload['data']['products'] *= 2
                return TransportResponse(200, {}, json.dumps(payload).encode())
            return response

    c = fixture_context()
    result = DouyinConnector(Oversized()).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'


def test_order_window_split_always_progresses_and_never_silently_truncates():
    class Huge(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            if '/trade/order/' not in path:
                return super().request(method, path, query, body, deadline)
            prefix = 'update_order' if 'update_order_start_time' in query else 'create_order'
            width = query[f'{prefix}_end_time'] - query[f'{prefix}_start_time']
            data = {'error_code': 0, 'orders': [], 'page': {'total': 10001 if width > 1 else 0, 'page_num': 1, 'page_size': query['page_size']}}
            return TransportResponse(200, {}, json.dumps({'data': data, 'extra': {'error_code': 0, 'sub_error_code': 0}}).encode())

    c = fixture_context()
    result = DouyinConnector(Huge(), max_requests=200, deadline_seconds=10).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert result['coverage']['orders']['quality'] == 'UNAVAILABLE'
    assert result['coverage']['orders']['error_class'] == 'CALL_BUDGET_EXCEEDED'

    # A three-second range must split into smaller windows, including after overlap.
    result = DouyinConnector(Huge(), max_requests=50).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat('2026-11-15T00:00:03+08:00'))
    assert result['coverage']['orders']['quality'] == 'COMPLETE'


def test_http_token_structure_and_header_are_separate_from_api_wrappers():
    class FakeResponse:
        status = 200
        headers = {}

        def __init__(self, payload):
            self.payload = payload

        def read(self, limit):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    requests = []

    class Opener:
        def open(self, request, timeout):
            requests.append(request)
            if '/oauth/client_token/' in request.full_url:
                return FakeResponse({'data': {'access_token': 'isolated-test-token', 'expires_in': 3600}})
            return FakeResponse({'data': {'error_code': 0, 'records': [], 'total': 0}})

    http = HttpTransport('unit-test-key', 'unit-test-secret', opener=Opener())
    case = MANIFEST['cases'][6]['request']
    response = http.request(**case)
    assert response.status == 200
    assert requests[0].get_method() == 'POST'
    assert json.loads(requests[0].data)['grant_type'] == 'client_credential'
    assert requests[1].get_header('Access-token') == 'isolated-test-token'
    assert requests[1].get_header('Content-type') == 'application/json'
    assert requests[1].full_url.startswith('https://open.douyin.com/')
    assert 'poi_ids=%5B%22900000000000101%22%5D' in requests[1].full_url


def test_live_refund_semantics_stay_unavailable_without_official_acceptance():
    class UnverifiedLive(MockTransport):
        is_mock = False
        refund_date_filter_verified = False

    c = fixture_context()
    result = DouyinConnector(UnverifiedLive()).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert result['coverage']['after_sales']['quality'] == 'UNAVAILABLE'
    assert all(a['completed_business_date'] is None for a in result['after_sales'])


def test_dynamic_verification_cursor_is_relative_to_filtered_window():
    transport = MockTransport()
    query = dict(MANIFEST['cases'][6]['request']['query'], start_time=1794722400, size=2)
    first = transport.request('GET', PATH_VERIFY, query).json()['data']['records']
    assert len(first) == 2
    query['cursor'] = first[-1]['cursor']
    assert transport.request('GET', PATH_VERIFY, query).json()['data']['records'] == []


PATH_VERIFY = '/goodlife/v1/fulfilment/certificate/verify_record/query/'


def test_mock_cursor_from_another_endpoint_is_rejected():
    case = MANIFEST['cases'][1]['request']
    with pytest.raises(DouyinError):
        MockTransport().request('GET', case['path'], dict(case['query'], cursor='mock-verify-2'))


@pytest.mark.parametrize('mutation', ['missing_extra', 'invalid_error_code', 'missing_base_response'])
def test_incomplete_error_layers_do_not_make_a_success_page(mutation):
    class BrokenErrors(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            response = super().request(method, path, query, body, deadline)
            if 'product/online' in path:
                payload = response.json()
                if mutation == 'missing_extra':
                    payload.pop('extra')
                elif mutation == 'invalid_error_code':
                    payload['extra']['error_code'] = False
                else:
                    payload.pop('BaseResp')
                return TransportResponse(200, {}, json.dumps(payload).encode())
            return response

    c = fixture_context()
    result = DouyinConnector(BrokenErrors()).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'


@pytest.mark.parametrize('scenario,expected_attempts', [('network-timeout', 3), ('error-rate-limit', 3), ('error-no-app-scope', 1), ('error-no-merchant-auth', 1)])
def test_only_transient_read_errors_are_retried(scenario, expected_attempts):
    transport = MockTransport(scenario)
    c = fixture_context()
    waits = []
    DouyinConnector(transport, sleeper=waits.append).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert sum('/trade/order/' in r['path'] for r in transport.requests) == expected_attempts
    assert len(waits) == expected_attempts - 1


def test_http_rate_limit_plain_text_body_honors_retry_after():
    class RateLimited(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            if '/trade/order/' in path:
                return TransportResponse(429, {'Retry-After': '25'}, b'busy')
            return super().request(method, path, query, body, deadline)

    waits = []
    c = fixture_context()
    result = DouyinConnector(RateLimited(), sleeper=waits.append).fetch_snapshot(c['account_id'], c['poi_id'], date(2026, 11, 15), datetime.fromisoformat(c['as_of']))
    assert waits == [25.0, 25.0]
    assert result['coverage']['orders']['quality'] == 'UNAVAILABLE'
    assert result['coverage']['orders']['error_class'] == 'RATE_LIMITED'


@pytest.mark.parametrize('field,value', [('merchant_info', []), ('products', 'invalid'), ('certificate', [1]), ('pay_amount', True)])
def test_malformed_optional_order_values_are_isolated_not_crashes(field, value):
    from app.douyin.normalize import normalize_order
    raw = json.loads((CONTRACT / 'fixtures/orders-page-1.json').read_text(encoding='utf-8'))['data']['orders'][0]
    record = normalize_order({**raw, field: value}, 'e', MANIFEST['mock_account_id'], {'900000000000201'})
    assert record['issues']


def test_mock_refund_day_evidence_does_not_invent_intraday_timestamps():
    case = MANIFEST['cases'][9]['request']
    with pytest.raises(DouyinError, match='MOCK_WINDOW_UNSUPPORTED'):
        MockTransport().request('GET', case['path'], dict(case['query'], refund_done_end_time=1794715200))


def test_page_callbacks_receive_validated_pages_and_independent_copies():
    pages, starts, ends = [], [], []

    def start(call):
        starts.append((call['id'], call['endpoint']))
        handle = object()
        call['query']['account_id'] = 'callback-mutation'
        return handle

    def end(call, handle):
        assert handle is not None
        assert call['success'] is True
        assert call['duration_ms'] >= 0
        ends.append(call['id'])
        call['query']['account_id'] = 'callback-mutation'

    def page(**data):
        pages.append({**data, 'query': dict(data['query'])})
        data['query']['account_id'] = 'callback-mutation'
        if data['query'].get('poi_ids'):
            data['query']['poi_ids'].append('callback-mutation')
        if data['next_query'] is not None:
            data['next_query']['account_id'] = 'callback-mutation'
        if data['raw_batch']:
            data['raw_batch'][0].clear()

    result = snapshot(on_page=page, on_call_start=start, on_call_end=end)
    baseline = snapshot()
    assert result['orders'] == baseline['orders']
    assert result['products'] == baseline['products']
    assert [ref for ref, _ in starts] == ends
    assert all(e['query']['account_id'] == MANIFEST['mock_account_id'] for e in result['evidence'])
    assert all(p['evidence_ref'] in ends for p in pages)
    product_pages = [p for p in pages if p['endpoint'] == 'products']
    assert [p['page_count'] for p in product_pages] == [1, 2]
    assert [p['terminal'] for p in product_pages] == [False, True]
    assert product_pages[0]['next_query']['cursor']
    assert product_pages[1]['next_query'] is None
    verification_pages = [p for p in pages if p['endpoint'] == 'verifications']
    assert verification_pages[-1]['terminal'] is True
    assert verification_pages[-1]['raw_batch'] == []


def test_completed_first_page_is_delivered_before_second_page_failure():
    pages = []

    class SecondPageFails(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            if 'product/online' in path and query.get('cursor'):
                raise DouyinError('APP_PERMISSION_MISSING')
            return super().request(method, path, query, body, deadline)

    context = fixture_context()
    result = DouyinConnector(SecondPageFails(), on_page=lambda **page: pages.append(page)).fetch_snapshot(
        context['account_id'], context['poi_id'], date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']))
    committed = [p for p in pages if p['endpoint'] == 'products']
    assert len(committed) == 1 and len(committed[0]['raw_batch']) == 1
    assert committed[0]['terminal'] is False
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'


def test_invalid_pagination_never_reaches_page_callback():
    pages = []

    class InvalidPage(MockTransport):
        def request(self, method, path, query, body=None, deadline=None):
            response = super().request(method, path, query, body, deadline)
            if 'product/online' in path:
                payload = response.json()
                payload['data'].pop('has_more')
                return TransportResponse(200, {}, json.dumps(payload).encode())
            return response

    context = fixture_context()
    result = DouyinConnector(InvalidPage(), on_page=lambda **page: pages.append(page)).fetch_snapshot(
        context['account_id'], context['poi_id'], date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']))
    assert result['coverage']['products']['quality'] == 'UNAVAILABLE'
    assert not any(p['endpoint'] == 'products' for p in pages)


def test_call_callbacks_bracket_every_retry_and_preserve_start_handles():
    transport = MockTransport('network-timeout')
    started, ended = [], []

    def start(call):
        # This attempt has not reached the transport yet.
        assert len(transport.requests) == len(started)
        started.append(call)
        return ('persisted-invocation', call['id'])

    def end(call, handle):
        assert handle == ('persisted-invocation', call['id'])
        assert len(transport.requests) == len(ended) + 1
        ended.append(call)

    context = fixture_context()
    result = DouyinConnector(transport, sleeper=lambda _: None, on_call_start=start, on_call_end=end).fetch_snapshot(
        context['account_id'], context['poi_id'], date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']))
    assert len(started) == len(ended) == len(transport.requests)
    failed = [call for call in ended if call['endpoint'] == 'orders']
    assert len(failed) == 3
    assert all(call['success'] is False and call['error_class'] == 'READ_TIMEOUT' for call in failed)
    assert all('success' not in call for call in started)
    assert result['coverage']['orders']['quality'] == 'UNAVAILABLE'


@pytest.mark.parametrize('hook', ['on_call_start', 'on_call_end', 'on_page'])
@pytest.mark.parametrize('provider_error_type', [False, True])
def test_callback_failures_escape_without_platform_failure_downgrade(hook, provider_error_type):
    class LostLease(RuntimeError):
        pass

    error = DouyinError('CALLBACK_ABORT') if provider_error_type else LostLease('expired worker')
    transport = MockTransport()

    def abort(*args, **kwargs):
        raise error

    context = fixture_context()
    with pytest.raises(type(error)) as caught:
        DouyinConnector(transport, **{hook: abort}).fetch_snapshot(
            context['account_id'], context['poi_id'], date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']))
    assert caught.value is error
    assert len(transport.requests) == (0 if hook == 'on_call_start' else 1)


def test_unexpected_transport_error_still_finishes_call_callback_once():
    ended = []

    class UnexpectedFailure(MockTransport):
        def request(self, *args, **kwargs):
            raise RuntimeError('private transport diagnostic')

    context = fixture_context()
    with pytest.raises(RuntimeError, match='private transport diagnostic'):
        DouyinConnector(UnexpectedFailure(), on_call_end=lambda call, handle: ended.append(call)).fetch_snapshot(
            context['account_id'], context['poi_id'], date.fromisoformat(context['business_date']), datetime.fromisoformat(context['as_of']))
    assert len(ended) == 1
    assert ended[0]['success'] is False and ended[0]['error_class'] == 'RuntimeError'
    assert 'private transport diagnostic' not in json.dumps(ended)
