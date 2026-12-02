"""Network-free official-format replay and fixed-host HTTPS transport."""

import hashlib
import json
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .contracts import CONTRACT_DIR, DouyinError, PATHS, read_json, validate_request


@dataclass(frozen=True)
class TransportResponse:
    status: int
    headers: dict
    body: bytes

    def json(self):
        try:
            return json.loads(self.body)
        except (ValueError, UnicodeDecodeError, TypeError) as exc:
            raise DouyinError('INVALID_RESPONSE', '平台响应不是有效JSON') from exc


class MockTransport:
    """The manifest is a golden replay; other valid queries filter the same dataset."""

    is_mock = True
    live_ready = False

    def __init__(self, scenario='normal', fixtures_dir=None, endpoint_faults=None):
        self.directory = CONTRACT_DIR if fixtures_dir is None else Path(fixtures_dir)
        if self.directory.name == 'fixtures':
            self.directory = self.directory.parent
        self.manifest = read_json(self.directory / 'manifest.json')
        scenarios = {case['scenario'] for case in self.manifest['cases']}
        if scenario not in scenarios:
            raise ValueError(f'未知 Mock 场景: {scenario}')
        self.scenario = scenario
        self.endpoint_faults = dict(endpoint_faults or {})
        if any(key not in PATHS or value not in scenarios for key, value in self.endpoint_faults.items()):
            raise ValueError('未知端点或故障场景')
        self.requests = []
        self.token_refresh_count = 0
        self._dataset = self._load_dataset()

    def _load(self, name):
        return read_json(self.directory / 'fixtures' / f'{name}.json')

    def _load_dataset(self):
        result = {'shops': self._load('shops-success')['data']['pois']}
        for endpoint, names, key in (
            ('products', ['products-page-1', 'products-page-2'], 'products'),
            ('orders', ['orders-page-1', 'orders-page-2', 'orders-page-3'], 'orders'),
            ('verifications', ['verifications-page-1', 'verifications-page-2'], 'records'),
            ('refunds', ['refunds-success-page-1', 'refunds-success-page-2', 'refunds-processing'], 'after_sale_order_list'),
        ):
            result[endpoint] = [record for name in names for record in self._load(name)['data'][key]]
        if self.scenario == 'empty-store':
            for key in ('products', 'orders', 'verifications', 'refunds'):
                result[key] = []
        if self.scenario == 'empty-scope':
            result['shops'] = []
        variants = {'missing-optional-field': 'orders-missing-pay-amount', 'forward-compatible-enum': 'orders-unknown-status', 'forward-compatible-field': 'orders-future-field'}
        if self.scenario in variants:
            result['orders'] = self._load(variants[self.scenario])['data']['orders']
        return result

    def refresh_token(self, deadline=None):
        self.token_refresh_count += 1

    def request(self, method, path, query, body=None, deadline=None):
        endpoint = validate_request(method, path, query)
        if body is not None:
            raise DouyinError('INVALID_REQUEST', '只读查询不接受请求体')
        if query['account_id'] != self.manifest['mock_account_id']:
            raise DouyinError('SCOPE_MISMATCH', 'Mock 账户不匹配')
        if endpoint == 'verifications' and query['poi_ids'] != [self.manifest['mock_poi_id']]:
            raise DouyinError('SCOPE_MISMATCH', 'Mock 门店范围不匹配')
        if deadline is not None and time.monotonic() >= deadline:
            raise DouyinError('DEADLINE_EXCEEDED', '任务截止时间已到')
        fixed_upper = int(datetime.fromisoformat(self.manifest['as_of']).timestamp())
        if any(key.endswith('_time') and type(value) is int and value > fixed_upper for key, value in query.items()):
            raise DouyinError('INVALID_REQUEST', '查询上界超过演示固定时钟')
        self.requests.append({'method': method, 'path': path, 'query': dict(query)})
        effective_scenario = self.endpoint_faults.get(endpoint, self.scenario)
        # Preserve every published request/response exactly, independent of dynamic paging.
        for case in self.manifest['cases']:
            if case['scenario'] == effective_scenario and case['request'] == {'method': method, 'path': path, 'query': query}:
                return self._case_response(case)
        fault_scenario = effective_scenario.startswith('error-') or effective_scenario == 'network-timeout'
        if fault_scenario and (endpoint in self.endpoint_faults or endpoint == 'orders'):
            case = next(c for c in self.manifest['cases'] if c['scenario'] == effective_scenario)
            return self._case_response(case)
        return self._dynamic(endpoint, query)

    def _case_response(self, case):
        if 'transport_error' in case:
            raise DouyinError(case['transport_error']['kind'], '模拟读取超时', retryable=True)
        return TransportResponse(case['response_http_status'], {}, (self.directory / case['response_file']).read_bytes())

    def _dynamic(self, endpoint, query):
        records = list(self._dataset[endpoint])
        if endpoint == 'orders':
            for prefix, field in [('update_order', 'update_order_time'), ('create_order', 'create_order_time')]:
                if f'{prefix}_start_time' in query:
                    records = [r for r in records if query[f'{prefix}_start_time'] <= r.get(field, -1) < query[f'{prefix}_end_time']]
        elif endpoint == 'verifications':
            records = [r for r in records if query['start_time'] <= r['verify_time'] < query['end_time']]
        elif endpoint == 'refunds':
            records = [r for r in records if r['status'] == query['refund_status']]
            # Fixture dates are explicitly established by the manifest, not raw time fields.
            source_start = int(datetime.fromisoformat(self.manifest['business_date'] + 'T00:00:00+08:00').timestamp())
            source_end = source_start + 86400
            prefix = 'refund_done' if query['refund_status'] == 50 else 'create_order'
            window_start, window_end = query.get(f'{prefix}_start_time'), query.get(f'{prefix}_end_time')
            if window_start is None or window_end is None:
                raise DouyinError('INVALID_REQUEST', '售后状态与查询时间依据不匹配')
            if window_end <= source_start or window_start >= source_end:
                records = []
            elif records and not (window_start <= source_start and window_end >= source_end):
                raise DouyinError('MOCK_WINDOW_UNSUPPORTED', '固定样例仅证明业务日归属，未提供日内退款时间')
        size = query.get('count', query.get('page_size', query.get('size')))
        if endpoint in {'shops', 'orders'}:
            page = query.get('page_num', query.get('page'))
            offset = (page - 1) * size
        else:
            cursor = query.get('cursor', '0')
            known = {'0': 0}
            if endpoint == 'products':
                known.update({'': 0, 'mock-goods-next': 1})
            elif endpoint == 'refunds':
                known['mock-refund-next'] = 1
            else:
                known.update({r['cursor']: i + 1 for i, r in enumerate(records)})
            if cursor in known:
                offset = known[cursor]
            elif cursor.startswith(f'mock-{endpoint}:') and cursor.split(':')[-1].isdigit():
                offset = int(cursor.split(':')[-1])
            else:
                raise DouyinError('INVALID_REQUEST', '未识别的分页游标')
            if offset > len(records):
                raise DouyinError('INVALID_REQUEST', '游标超出查询结果')
        batch = records[offset:offset + size]
        data = {'error_code': 0, 'description': ''}
        list_key = {'shops': 'pois', 'products': 'products', 'orders': 'orders', 'verifications': 'records', 'refunds': 'after_sale_order_list'}[endpoint]
        data[list_key] = batch
        if endpoint in {'shops', 'verifications'}:
            data['total'] = len(records)
        elif endpoint == 'orders':
            data['page'] = {'page_num': page, 'page_size': size, 'total': len(records)}
        else:
            more = offset + len(batch) < len(records)
            data['has_more'] = more
            data['next_cursor' if endpoint == 'products' else 'cursor'] = f'mock-{endpoint}:{offset + len(batch)}' if more else ''
        response = {'data': data, 'extra': {'error_code': 0, 'description': '', 'sub_error_code': 0, 'sub_description': '', 'logid': f'mock-dynamic-{endpoint}-{offset}', 'now': int(datetime.fromisoformat(self.manifest['as_of']).timestamp())}}
        if endpoint == 'products':
            response['BaseResp'] = {'StatusCode': 0, 'StatusMessage': ''}
        return TransportResponse(200, {}, json.dumps(response, ensure_ascii=False).encode())


class TokenCache:
    """One lock covers check+obtain; callers share the application cache below."""

    def __init__(self, obtain, clock=time.monotonic):
        self._obtain, self._clock = obtain, clock
        self._lock = threading.Lock()
        self._token = None
        self._expires_at = 0

    def get(self, *, rejected_token=None, deadline=None):
        remaining = None if deadline is None else max(0, deadline - time.monotonic())
        acquired = self._lock.acquire() if remaining is None else self._lock.acquire(timeout=remaining)
        if not acquired:
            raise DouyinError('DEADLINE_EXCEEDED', '等待应用 token 超时')
        try:
            needs_refresh = not self._token or self._clock() >= self._expires_at - 300
            # Concurrent failures for the old token trigger only one forced refresh.
            needs_refresh |= rejected_token is not None and rejected_token == self._token
            if needs_refresh:
                payload = self._obtain() if deadline is None else self._obtain_with_deadline(deadline)
                token, expires = payload.get('access_token'), payload.get('expires_in')
                if not isinstance(token, str) or not token or type(expires) is not int or expires <= 0:
                    raise DouyinError('TOKEN_INVALID_RESPONSE', 'token 或有效期缺失')
                self._token, self._expires_at = token, self._clock() + expires
            return self._token
        finally:
            self._lock.release()

    def _obtain_with_deadline(self, deadline):
        if time.monotonic() >= deadline:
            raise DouyinError('DEADLINE_EXCEEDED', '申请 token 前预算耗尽')
        return self._obtain(deadline=deadline)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise DouyinError('UNSAFE_REDIRECT', '禁止重定向离开固定平台地址')


class HttpTransport:
    """Only five allowlisted GET paths; token POST is private to this adapter.

    JSON token encoding and JSON-array poi_ids encoding are provisional and must
    be verified in the official environment. Implementing this adapter grants no
    authorization or connection readiness.
    """

    is_mock = False
    live_ready = False
    live_blockers = [
        'token 请求与响应格式及线上编码尚未通过官方环境验收',
        'poi_ids 查询编码尚未通过官方环境验收',
        'SKU 关联、账户范围、分页及权限尚未通过官方环境验收',
        '退款完成日期跨日边界尚未通过官方环境验收',
    ]
    refund_date_filter_verified = False
    _caches = {}
    _caches_lock = threading.Lock()

    def __init__(self, client_key, client_secret, *, opener=None, token_cache=None):
        self._client_key, self._client_secret = client_key, client_secret
        self._opener = opener or urllib.request.build_opener(_NoRedirect())
        self._local = threading.local()
        if token_cache is not None:
            self._tokens = token_cache
        else:
            key = hashlib.sha256(f'{client_key}\0{client_secret}'.encode()).digest()
            with self._caches_lock:
                self._tokens = self._caches.setdefault(key, TokenCache(self._obtain_token))

    def _http(self, method, path, query, body, headers, deadline):
        remaining = 15.0 if deadline is None else min(15.0, deadline - time.monotonic())
        if remaining <= 0:
            raise DouyinError('DEADLINE_EXCEEDED', '外部请求截止时间已到')
        encoded_query = {k: json.dumps(v, separators=(',', ':')) if isinstance(v, list) else v for k, v in query.items()}
        url = 'https://open.douyin.com' + path
        if encoded_query:
            url += '?' + urllib.parse.urlencode(encoded_query)
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=min(3.0, remaining)) as response:
                # Connection timeout is 3s; where urllib exposes the socket, reads use 15s.
                connection = getattr(getattr(getattr(response, 'fp', None), 'raw', None), '_sock', None)
                if connection is not None:
                    connection.settimeout(remaining)
                data = response.read(8 * 1024 * 1024 + 1)
                if len(data) > 8 * 1024 * 1024:
                    raise DouyinError('RESPONSE_TOO_LARGE', '响应超过8MB限制')
                if deadline is not None and time.monotonic() >= deadline:
                    raise DouyinError('DEADLINE_EXCEEDED', '读取响应超出任务预算')
                return TransportResponse(response.status, dict(response.headers), data)
        except urllib.error.HTTPError as exc:
            return TransportResponse(exc.code, dict(exc.headers), exc.read(8 * 1024 * 1024))
        except (TimeoutError, socket.timeout) as exc:
            raise DouyinError('READ_TIMEOUT', '平台请求超时', retryable=True) from exc
        except urllib.error.URLError as exc:
            raise DouyinError('NETWORK_ERROR', '无法连接平台', retryable=True) from exc

    def _obtain_token(self, deadline=None):
        if not self._client_key or not self._client_secret:
            raise DouyinError('CREDENTIALS_MISSING', '未配置应用凭据')
        body = json.dumps({'client_key': self._client_key, 'client_secret': self._client_secret, 'grant_type': 'client_credential'}).encode()
        response = self._http('POST', '/oauth/client_token/', {}, body, {'Content-Type': 'application/json'}, deadline)
        payload = response.json()
        data = payload.get('data')
        if response.status != 200 or not isinstance(data, dict) or data.get('error_code', 0) != 0:
            raise DouyinError('TOKEN_REQUEST_FAILED', '申请应用 token 失败')
        return data

    def refresh_token(self, deadline=None):
        return self._tokens.get(rejected_token=getattr(self._local, 'last_token', None), deadline=deadline)

    def request(self, method, path, query, body=None, deadline=None):
        validate_request(method, path, query)
        if body is not None:
            raise DouyinError('INVALID_REQUEST', '只读查询不接受请求体')
        token = self._tokens.get(deadline=deadline)
        self._local.last_token = token
        return self._http(method, path, query, None, {'access-token': token,
                                                      'Content-Type': 'application/json'}, deadline)
