"""Read-only Meituan catering contract boundaries."""

import json
from copy import deepcopy
from datetime import date
from pathlib import Path

PRODUCTS_PATH = '/tuangou/ng/coupon/querySetMealListV1'
VERIFICATIONS_PATH = '/tuangou/coupon/queryListByDate'
CONTRACT_VERSION = '2026-11-17.m1'
CONTRACT_DIR = Path(__file__).resolve().parents[3] / 'docs/contracts/meituan'


class MeituanError(Exception):
    """Safe error code only; never forward arbitrary upstream messages."""


def fixture_context():
    manifest = json.loads((CONTRACT_DIR / 'manifest.json').read_text(encoding='utf-8'))
    return dict(account_id=manifest['mock_account_id'], poi_id=manifest['mock_poi_id'],
                business_date=manifest['business_date'], as_of=manifest['as_of'])


def validate_request(method, path, biz):
    if method != 'POST' or path not in {PRODUCTS_PATH, VERIFICATIONS_PATH}:
        raise MeituanError('READ_ONLY_PATH_REQUIRED')
    allowed = {'offset', 'limit', 'saleStatus', 'hideStatus', 'poiShowStatus'} if path == PRODUCTS_PATH else {'offset', 'limit', 'date'}
    if not isinstance(biz, dict) or set(biz) - allowed:
        raise MeituanError('INVALID_REQUEST')
    if type(biz.get('offset')) is not int or biz['offset'] < 0:
        raise MeituanError('INVALID_OFFSET')
    maximum = 100 if path == PRODUCTS_PATH else 200
    if type(biz.get('limit')) is not int or not 1 <= biz['limit'] <= maximum:
        raise MeituanError('INVALID_LIMIT')
    if path == VERIFICATIONS_PATH:
        try:
            if date.fromisoformat(biz['date']).isoformat() != biz['date']:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise MeituanError('INVALID_DATE') from None
    for key, choices in (('saleStatus', {0, 1, 4}), ('hideStatus', {-1, 0, 1}), ('poiShowStatus', {0, 1})):
        if key in biz and (type(biz[key]) is not int or biz[key] not in choices):
            raise MeituanError('INVALID_FILTER')


class MockTransport:
    """Exact local requests; deliberately provides no HTTP or credentials."""

    is_mock = True
    live_ready = False

    def __init__(self, scenario='normal', fixtures_dir=None):
        if scenario not in {'normal', 'empty-store'}:
            raise MeituanError('UNKNOWN_SCENARIO')
        self.context = fixture_context()
        directory = Path(fixtures_dir) if fixtures_dir is not None else CONTRACT_DIR / 'fixtures'
        self.fixture = json.loads((directory / (scenario + '.json')).read_text(encoding='utf-8'))
        if self.fixture.get('synthetic') is not True:
            raise MeituanError('SYNTHETIC_FIXTURE_REQUIRED')

    def request(self, method, path, biz, *, account_id, poi_id):
        validate_request(method, path, biz)
        if (account_id, poi_id) != (self.context['account_id'], self.context['poi_id']):
            raise MeituanError('BINDING_MISMATCH')
        if path == VERIFICATIONS_PATH and biz['date'] != self.context['business_date']:
            raise MeituanError('FIXTURE_DATE_MISMATCH')
        endpoint = 'products' if path == PRODUCTS_PATH else 'verifications'
        # Filters require separately specified fixture cases; never silently ignore them.
        expected_keys = {'offset', 'limit'} | ({'date'} if endpoint == 'verifications' else set())
        if set(biz) != expected_keys:
            raise MeituanError('FIXTURE_NOT_FOUND')
        for page in self.fixture[endpoint]:
            if (page['offset'], page['limit']) == (biz['offset'], biz['limit']):
                return deepcopy(page['response'])
        raise MeituanError('FIXTURE_NOT_FOUND')
