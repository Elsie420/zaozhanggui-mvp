"""Versioned local contract metadata. No business report values live here."""

import json
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

CONTRACT_VERSION = '2026-11-16.m1'
CONTRACT_DIR = Path(__file__).resolve().parents[3] / 'docs' / 'contracts' / 'douyin'
PATHS = {
    'shops': '/goodlife/v1/shop/poi/query/',
    'products': '/goodlife/v1/goods/product/online/query/',
    'orders': '/goodlife/v1/trade/order/query/',
    'verifications': '/goodlife/v1/fulfilment/certificate/verify_record/query/',
    'refunds': '/goodlife/v1/akte/after_sale/order/query/',
}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def fixture_context():
    manifest = read_json(CONTRACT_DIR / 'manifest.json')
    keys = ('business_date', 'as_of', 'timezone', 'mock_account_id', 'mock_poi_id', 'fixture_version', 'source_environment')
    context = {key: manifest[key] for key in keys}
    context.update(account_id=context['mock_account_id'], poi_id=context['mock_poi_id'], dataset_version=context['fixture_version'])
    return context


class DouyinError(Exception):
    def __init__(self, kind, message='', *, code=None, logid=None, retryable=False, retry_after=None):
        self.kind, self.code, self.logid = kind, code, logid
        self.retryable, self.retry_after = retryable, retry_after
        super().__init__(f'{kind}: {message or kind}')


def validate_request(method, path, query):
    if method != 'GET' or path not in PATHS.values():
        raise DouyinError('INVALID_REQUEST', '仅支持已登记的抖音只读端点')
    if not isinstance(query, dict):
        raise DouyinError('INVALID_REQUEST', 'query 必须是对象')
    endpoint = next(key for key, value in PATHS.items() if value == path)
    allowed = {
        'shops': {'account_id', 'page', 'size'},
        'products': {'account_id', 'goods_query_type', 'count', 'cursor'},
        'orders': {'account_id', 'page_num', 'page_size', 'create_order_start_time', 'create_order_end_time', 'update_order_start_time', 'update_order_end_time'},
        'verifications': {'account_id', 'cursor', 'size', 'start_time', 'end_time', 'poi_ids'},
        'refunds': {'account_id', 'cursor', 'page_size', 'refund_status', 'refund_done_start_time', 'refund_done_end_time', 'create_order_start_time', 'create_order_end_time'},
    }[endpoint]
    if set(query) - allowed or not isinstance(query.get('account_id'), str) or not query['account_id']:
        raise DouyinError('INVALID_REQUEST', '账户或查询参数不受支持')
    for name, maximum in ({'shops': {'page': None, 'size': 50}, 'products': {'count': 50}, 'orders': {'page_num': None, 'page_size': 100}, 'verifications': {'size': 20}, 'refunds': {'page_size': 100}}[endpoint]).items():
        value = query.get(name)
        if type(value) is not int or value < 1 or (maximum and value > maximum):
            raise DouyinError('INVALID_REQUEST', f'{name} 超出范围')
    if 'cursor' in query and not isinstance(query['cursor'], str):
        raise DouyinError('INVALID_REQUEST', '游标必须保持字符串')
    if endpoint in {'verifications', 'refunds'} and 'cursor' not in query:
        raise DouyinError('INVALID_REQUEST', '缺少首游标')
    if endpoint == 'products' and query.get('goods_query_type') != 3:
        raise DouyinError('INVALID_REQUEST', '仅实现服务商应用商品查询 profile=3')
    if endpoint == 'verifications' and (not isinstance(query.get('poi_ids'), list) or not query['poi_ids'] or any(not isinstance(p, str) or not p for p in query['poi_ids'])):
        raise DouyinError('INVALID_REQUEST', '必须明确绑定门店范围')
    pairs = [('start_time', 'end_time'), ('create_order_start_time', 'create_order_end_time'), ('update_order_start_time', 'update_order_end_time'), ('refund_done_start_time', 'refund_done_end_time')]
    has_window = False
    for start, end in pairs:
        if start not in query and end not in query:
            continue
        a, b = query.get(start), query.get(end)
        if type(a) is not int or type(b) is not int or a < 0 or a >= b or b - a > 31 * 86400:
            raise DouyinError('INVALID_REQUEST', '时间窗必须成对、递增且不超过31天')
        has_window = True
    if endpoint in {'orders', 'verifications', 'refunds'} and not has_window:
        raise DouyinError('INVALID_REQUEST', '缺少明确查询时间窗')
    if endpoint == 'refunds' and query.get('refund_status') not in {9, 10, 20, 25, 30, 40, 50, 59}:
        raise DouyinError('INVALID_REQUEST', '未支持的售后查询状态')
    return endpoint


def parse_error(payload, status=200, headers=None):
    if not isinstance(payload, dict):
        raise DouyinError('INVALID_RESPONSE', '响应不是JSON对象')
    extra = payload.get('extra') or {}
    logid = extra.get('logid') if isinstance(extra, dict) else None
    codes = []
    for layer, fields in ((payload.get('data'), ('error_code',)), (extra, ('error_code', 'sub_error_code')), (payload.get('BaseResp'), ('StatusCode',))):
        if isinstance(layer, dict):
            codes.extend(layer.get(key) for key in fields if layer.get(key) not in (None, 0))
    code = codes[0] if codes else None
    kinds = {2190008: 'TOKEN_EXPIRED', 2190002: 'TOKEN_EXPIRED', 2190004: 'APP_PERMISSION_MISSING', 2119005: 'MERCHANT_AUTH_REQUIRED', 2119003: 'RATE_LIMITED'}
    if code is not None or status >= 400:
        kind = kinds.get(code, 'RATE_LIMITED' if status == 429 else 'PLATFORM_ERROR')
        retry_after = None
        raw_delay = next((v for k, v in (headers or {}).items() if k.lower() == 'retry-after'), '0')
        try:
            retry_after = float(raw_delay)
            if not math.isfinite(retry_after):
                retry_after = None
        except (ValueError, TypeError):
            try:
                retry_after = max(0, (parsedate_to_datetime(raw_delay) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
        raise DouyinError(kind, '平台返回业务错误', code=code or status, logid=logid, retryable=kind == 'RATE_LIMITED' or status >= 500, retry_after=retry_after)
    if not isinstance(payload.get('data'), dict) or type(payload['data'].get('error_code')) is not int:
        raise DouyinError('INVALID_RESPONSE', '缺少业务错误状态', logid=logid)
    if not isinstance(extra, dict) or any(type(extra.get(key)) is not int for key in ('error_code', 'sub_error_code')):
        raise DouyinError('INVALID_RESPONSE', '缺少有效平台扩展错误状态', logid=logid)
    return payload['data']
