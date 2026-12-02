"""Synthetic read-only adapter using saved official response structures.

Not wired to the runtime writer: the existing writer is Douyin-specific.
"""

import hashlib
import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from .contracts import CONTRACT_VERSION, PRODUCTS_PATH, VERIFICATIONS_PATH, MeituanError

SHANGHAI = timezone(timedelta(hours=8))
KNOWN_COUPON_STATUSES = {'未使用', '已使用', '已冻结', '作弊已冻结', '已退款'}
MENU_FIELDS = {'type', 'content', 'specification', 'price', 'total', 'choiceType', 'choiceNum', 'choiceTotal'}


def _yuan_to_fen(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = Decimal(str(value)) * 100
        if not number.is_finite() or number < 0 or number != number.to_integral_value():
            return None
        return int(number)
    except InvalidOperation:
        return None


def _product(raw):
    if not isinstance(raw, dict):
        return None
    identity = raw.get('dealId')
    if type(identity) not in {int, str} or not str(identity) or (type(identity) is int and identity <= 0):
        return None
    menu, issues = [], []
    try:
        parsed = json.loads(raw['dealMenu'])
        if not isinstance(parsed, list) or any(not isinstance(group, list) for group in parsed):
            raise ValueError
        for group in parsed:
            if any(not isinstance(row, dict) for row in group):
                raise ValueError
            menu.append([{k: v for k, v in row.items() if k in MENU_FIELDS and type(v) in {str, int, float}} for row in group])
    except (KeyError, TypeError, ValueError):
        menu = []
        issues.append('INVALID_MENU')
    price = _yuan_to_fen(raw.get('dealPrice'))
    if price is None:
        issues.append('MISSING_PRICE')
    if not isinstance(raw.get('dealTitle'), str) or not raw['dealTitle'].strip():
        issues.append('MISSING_TITLE')
    if type(raw.get('saleStatus')) is not int or raw['saleStatus'] not in {0, 1, 4}:
        issues.append('UNKNOWN_SALE_STATUS')
    if type(raw.get('isVoucher')) is not bool or type(raw.get('isHide')) is not bool:
        issues.append('MISSING_PRODUCT_FLAGS')
    variable = any(str(row.get('choiceType', '0')) != '0' or 'choiceNum' in row for group in menu for row in group)
    reason = 'VOUCHER' if raw.get('isVoucher') is True else 'VARIABLE_MENU' if variable else 'REQUIRES_MERCHANT_CONFIRMATION'
    # Even a fixed menu needs the owner's confirmed quantities and costs.
    return dict(platform_product_id=str(identity), title=raw.get('dealTitle') if isinstance(raw.get('dealTitle'), str) else None,
                price_fen=price, menu=menu,
                is_voucher=raw.get('isVoucher') if type(raw.get('isVoucher')) is bool else None,
                hidden=raw.get('isHide') if type(raw.get('isHide')) is bool else None,
                status_raw=raw.get('saleStatus') if type(raw.get('saleStatus')) is int else None,
                pricing_supported=False, pricing_block_reason=reason, issues=issues)


def _verification(raw, account_id, poi_id, business_date):
    if not isinstance(raw, dict) or not isinstance(raw.get('couponStatusDesc'), str) or raw['couponStatusDesc'] not in KNOWN_COUPON_STATUSES:
        return None, 'UNKNOWN_COUPON_STATUS'
    code = raw.get('couponCode')
    if not isinstance(code, str) or not code.strip():
        return None, 'MISSING_COUPON_ID'
    if raw['couponStatusDesc'] != '已使用':
        return None, None
    if type(raw.get('couponCancelStatus')) is not int or raw['couponCancelStatus'] not in {0, 1}:
        return None, 'INVALID_CANCEL_CAPABILITY'
    try:
        stamp = datetime.strptime(raw['couponUseTime'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=SHANGHAI)
    except (KeyError, TypeError, ValueError):
        return None, 'MISSING_VERIFICATION_TIME'
    if stamp.date() != business_date:
        return None, None
    identity = hashlib.sha256(json.dumps(['MEITUAN_CATERING', account_id, poi_id, code], ensure_ascii=False).encode()).hexdigest()
    return dict(platform_verify_id=identity, effective_status='VERIFIED', verified_at=stamp.isoformat(),
                amount_fen=None, status_raw='已使用', can_cancel=bool(raw['couponCancelStatus']),
                issues=['missing_verify_amount']), None


class MeituanConnector:
    def __init__(self, transport, *, max_requests=100, deadline_seconds=180, clock=None):
        if type(max_requests) is not int or max_requests < 1 or isinstance(deadline_seconds, bool) or not isinstance(deadline_seconds, (int, float)) or not math.isfinite(deadline_seconds) or deadline_seconds <= 0:
            raise ValueError('invalid request budget/deadline')
        # No live protocol exists here; fail closed even if passed an arbitrary transport.
        if getattr(transport, 'is_mock', False) is not True:
            raise ValueError('only synthetic transport is supported')
        self.transport, self.max_requests = transport, max_requests
        self.deadline_seconds, self.clock = deadline_seconds, clock or time.monotonic

    def fetch_snapshot(self, account_id, poi_id, business_date, as_of):
        if isinstance(business_date, str):
            business_date = date.fromisoformat(business_date)
        if type(business_date) is not date or not isinstance(as_of, datetime) or as_of.tzinfo is None:
            raise ValueError('business date and aware as_of are required')
        if not isinstance(account_id, str) or not account_id or not isinstance(poi_id, str) or not poi_id:
            raise ValueError('explicit account/poi binding is required')
        budget = {'requests': 0, 'started': self.clock()}
        evidence = []

        def request(path, biz):
            if self.clock() - budget['started'] >= self.deadline_seconds:
                raise MeituanError('DEADLINE_EXCEEDED')
            if budget['requests'] >= self.max_requests:
                raise MeituanError('REQUEST_BUDGET_EXCEEDED')
            budget['requests'] += 1
            payload = self.transport.request('POST', path, biz, account_id=account_id, poi_id=poi_id)
            if self.clock() - budget['started'] >= self.deadline_seconds:
                raise MeituanError('DEADLINE_EXCEEDED')
            if not isinstance(payload, dict) or payload.get('code') != 'OP_SUCCESS':
                raise MeituanError('PLATFORM_ERROR')
            data = payload.get('data')
            if not isinstance(data, dict):
                raise MeituanError('INVALID_RESPONSE')
            evidence.append(dict(id=f'meituan:{len(evidence) + 1}', method='POST', path=path, biz=dict(biz),
                                 synthetic=True, contract_version=CONTRACT_VERSION))
            return data

        def pages(endpoint):
            records, offset, total = [], 0, None
            while True:
                products = endpoint == 'products'
                biz = dict(offset=offset, limit=100 if products else 200)
                if not products:
                    biz['date'] = business_date.isoformat()
                data = request(PRODUCTS_PATH if products else VERIFICATIONS_PATH, biz)
                batch = data.get('dealInfos' if products else 'couponCodes')
                if not isinstance(batch, list) or len(batch) > biz['limit']:
                    raise MeituanError('INVALID_PAGE')
                records.extend(batch)
                offset += len(batch)
                if products:
                    more = data.get('hasMore')
                    if type(more) is not bool or (more and not batch):
                        raise MeituanError('INVALID_PAGINATION')
                    if not more:
                        return records
                else:
                    current = data.get('total')
                    if type(current) is not int or current < 0 or (total is not None and total != current):
                        raise MeituanError('INCONSISTENT_TOTAL')
                    total = current
                    if offset > total or (offset < total and not batch):
                        raise MeituanError('INCOMPLETE_PAGINATION')
                    if offset == total:
                        return records

        coverage = {key: dict(quality='UNAVAILABLE', reason='尚未确证完整官方接口覆盖', evidence_refs=[])
                    for key in ('orders', 'after_sales')}
        result = dict(platform='MEITUAN_CATERING', synthetic=True, contract_version=CONTRACT_VERSION,
                      business_date=business_date.isoformat(), as_of=as_of.isoformat(),
                      products=[], orders=[], verifications=[], after_sales=[], coverage=coverage, evidence=evidence)
        for endpoint in ('products', 'verifications'):
            start = len(evidence)
            try:
                raw = pages(endpoint)
            except MeituanError as error:
                # MeituanError codes are local constants, not upstream response text.
                coverage[endpoint] = dict(quality='UNAVAILABLE', reason=str(error), evidence_refs=[e['id'] for e in evidence[start:]])
                if endpoint == 'verifications':
                    coverage[endpoint]['count_quality'] = 'UNAVAILABLE'
                continue
            refs = [e['id'] for e in evidence[start:]]
            if endpoint == 'products':
                products = [_product(p) for p in raw]
                valid = [p for p in products if p is not None]
                ids = [p['platform_product_id'] for p in valid]
                if len(set(ids)) != len(ids):
                    coverage[endpoint] = dict(quality='UNAVAILABLE', reason='DUPLICATE_PRODUCT_PAGE', evidence_refs=refs)
                    continue
                partial = len(valid) != len(products) or any(p['issues'] for p in valid)
                result['products'] = valid
                coverage[endpoint] = dict(quality='PARTIAL' if partial else 'COMPLETE', evidence_refs=refs)
                if partial:
                    coverage[endpoint]['reason'] = '部分商品缺字段或状态未支持'
            else:
                unique, excluded_count, interpretable_count = {}, 0, 0
                observed, conflicts = {}, set()
                for item in raw:
                    # Without an event ID/version, contradictory observations do
                    # not establish the current state. Exclude this coupon.
                    code = item.get('couponCode') if isinstance(item, dict) else None
                    if isinstance(code, str) and code:
                        signature = [item.get(k) for k in ('couponStatusDesc', 'couponUseTime', 'couponCancelStatus')]
                        if code in observed and observed[code] != signature:
                            conflicts.add(code)
                        observed[code] = signature
                for item in raw:
                    code = item.get('couponCode') if isinstance(item, dict) else None
                    if isinstance(code, str) and code in conflicts:
                        continue
                    record, issue = _verification(item, account_id, poi_id, business_date)
                    excluded_count += bool(issue)
                    interpretable_count += issue is None
                    if record is not None:
                        unique[record['platform_verify_id']] = record
                result['verifications'] = list(unique.values())
                count_quality = 'UNAVAILABLE' if raw and not interpretable_count else 'PARTIAL'
                reason = '全部验券记录缺字段、状态未知或冲突，无法形成可用观察' if count_quality == 'UNAVAILABLE' else '撤销覆盖未验收；仅观察已使用券数，购买价不代表核销金额'
                coverage[endpoint] = dict(quality='UNAVAILABLE', count_quality=count_quality, evidence_refs=refs,
                                          reason=reason, excluded_record_count=excluded_count + len(conflicts))
        return result
