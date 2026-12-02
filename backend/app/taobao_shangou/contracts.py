"""Official-schema, synthetic-only catering in-store read contract."""

import json
from copy import deepcopy
from pathlib import Path

PRODUCTS_PATH = 'eleme.couponProduct.queryCouponItemByPage'
BILLS_PATH = 'eleme.couponBill.pageQueryInStoreBill'
CONTRACT_VERSION = '2026-11-17.t1'
CONTRACT_DIR = Path(__file__).resolve().parents[3] / 'docs/contracts/taobao-shangou'


class TaobaoError(Exception):
    """Safe local failure codes, never arbitrary upstream text."""


def fixture_context():
    return json.loads((CONTRACT_DIR / 'manifest.json').read_text(encoding='utf-8'))['context']


def validate_request(method, path, params):
    if method != 'POST' or path not in {PRODUCTS_PATH, BILLS_PATH}:
        raise TaobaoError('READ_ONLY_METHOD_REQUIRED')
    key = 'request' if path == PRODUCTS_PATH else 'pageQuery'
    if not isinstance(params, dict) or set(params) != {key} or not isinstance(params[key], dict):
        raise TaobaoError('INVALID_REQUEST')
    query = params[key]
    if type(query.get('shopId')) is not int or query['shopId'] <= 0:
        raise TaobaoError('INVALID_SHOP_ID')
    if path == PRODUCTS_PATH:
        if set(query) != {'shopId', 'pageIndex', 'pageSize'}:
            raise TaobaoError('UNSUPPORTED_FILTER')
        page, size = query.get('pageIndex'), query.get('pageSize')
        if type(size) is not int or not 1 <= size <= 100:
            raise TaobaoError('INVALID_PAGE_SIZE')
    else:
        if set(query) != {'shopId', 'page', 'beginBillDate', 'endBillDate'} or not isinstance(query['page'], dict) or set(query['page']) != {'pageNo', 'pageSize'}:
            raise TaobaoError('INVALID_BILL_QUERY')
        page, size = query['page'].get('pageNo'), query['page'].get('pageSize')
        # Local bounded mock policy; official documentation provides no maximum.
        if type(size) is not int or not 1 <= size <= 100:
            raise TaobaoError('INVALID_PAGE_SIZE')
        if any(type(query.get(k)) is not int for k in ('beginBillDate', 'endBillDate')) or query['beginBillDate'] > query['endBillDate']:
            raise TaobaoError('INVALID_BILL_RANGE')
    if type(page) is not int or page < 1:
        raise TaobaoError('INVALID_PAGE_NUMBER')


class MockTransport:
    is_mock = True
    live_ready = False

    def __init__(self, scenario='normal', fixtures_dir=None):
        if scenario not in {'normal', 'empty-store'}:
            raise TaobaoError('UNKNOWN_SCENARIO')
        self.context = fixture_context()
        directory = Path(fixtures_dir) if fixtures_dir else CONTRACT_DIR / 'fixtures'
        self.fixture = json.loads((directory / (scenario + '.json')).read_text(encoding='utf-8'))
        if self.fixture.get('synthetic') is not True:
            raise TaobaoError('SYNTHETIC_FIXTURE_REQUIRED')

    def request(self, method, path, params, *, account_id, poi_id):
        validate_request(method, path, params)
        key = 'request' if path == PRODUCTS_PATH else 'pageQuery'
        query = params[key]
        if (account_id, poi_id) != (self.context['account_id'], self.context['poi_id']) or str(query['shopId']) != poi_id:
            raise TaobaoError('BINDING_MISMATCH')
        for page in self.fixture['products' if path == PRODUCTS_PATH else 'bills']:
            if page['params'] == params:
                return deepcopy(page['response'])
        raise TaobaoError('FIXTURE_NOT_FOUND')
