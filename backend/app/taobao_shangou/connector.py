"""Read-only in-store mock; never treat settlement bills as payment orders."""

import hashlib
import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from .contracts import BILLS_PATH, CONTRACT_VERSION, PRODUCTS_PATH, TaobaoError

SHANGHAI = timezone(timedelta(hours=8))


def _fen(value):
    if type(value) not in {int, float, str}:
        return None
    try:
        amount = Decimal(str(value)) * 100
        return int(amount) if amount.is_finite() and amount >= 0 and amount == amount.to_integral_value() else None
    except InvalidOperation:
        return None


def _identity(value):
    return str(value) if type(value) is int and value > 0 else None


def _menu(raw):
    if not isinstance(raw, list):
        return [], ['INVALID_MENU']
    result = []
    for group in raw:
        if not isinstance(group, dict) or not isinstance(group.get('groupItems'), list) or not isinstance(group.get('groupRule'), dict):
            return [], ['INVALID_MENU']
        rule = group['groupRule']
        if not isinstance(group.get('groupName'), str) or type(rule.get('canPickRepeat')) is not bool or any(type(rule.get(k)) is not int or rule[k] < 0 for k in ('totalItemNum', 'pickNum')):
            return [], ['INVALID_MENU']
        items = []
        for item in group['groupItems']:
            if not isinstance(item, dict) or not isinstance(item.get('name'), str) or type(item.get('num')) not in {int, float} or not math.isfinite(item['num']) or item['num'] <= 0:
                return [], ['INVALID_MENU']
            items.append({k: v for k, v in item.items() if k in {'dishAttribute', 'numUnit', 'name', 'num', 'price'} and type(v) in {str, int, float} and (not isinstance(v, float) or math.isfinite(v))})
        result.append(dict(groupName=group['groupName'], groupRule={k: rule[k] for k in ('canPickRepeat', 'totalItemNum', 'pickNum')}, groupItems=items))
    return result, []


def _product(raw):
    if not isinstance(raw, dict) or not _identity(raw.get('itemId')):
        return None
    menu, issues = _menu(raw.get('packageGroups'))
    price = _fen(raw.get('salePrice'))
    title = raw.get('itemName') if isinstance(raw.get('itemName'), str) else None
    status = raw.get('status') if isinstance(raw.get('status'), str) else None
    kind = raw.get('itemType') if isinstance(raw.get('itemType'), str) else None
    if price is None or not title or status not in {'ONLINE', 'OFFLINE'} or kind not in {'GROUP_BUY', 'CASH_VOUCHER'}:
        issues.append('INCOMPLETE_PRODUCT')
    return dict(platform_product_id=str(raw['itemId']), title=title, price_fen=price, menu=menu,
                status_raw=status, item_type=kind, pricing_supported=False,
                pricing_block_reason='REQUIRES_MERCHANT_CONFIRMATION', issues=issues)


def _bill(raw, account_id, poi_id):
    if not isinstance(raw, dict) or not isinstance(raw.get('orderSubType'), str) or raw['orderSubType'] not in {'IN_STORE_TICKET_SETTLE', 'IN_STORE_TICKET_REFUND'}:
        return None
    if str(raw.get('shopId')) != poi_id or not isinstance(raw.get('ticketCode'), str) or not raw['ticketCode'] or not _identity(raw.get('useTransId')):
        return None
    digest = hashlib.sha256(json.dumps(['TAOBAO_SHANGOU_INSTORE', account_id, poi_id, raw['ticketCode']], ensure_ascii=False).encode()).hexdigest()
    result = dict(ticket_digest=digest, platform_use_trans_id=str(raw['useTransId']), order_sub_type=raw['orderSubType'], amount_unit='UNCONFIRMED')
    # Whitelist only; raw operator, notes and ticket codes never escape.
    for source, target in [('billDate', 'bill_date_raw'), ('useTime', 'use_time_raw'), ('refundTime', 'refund_time_raw'), ('reverseTime', 'reverse_time_raw')]:
        if type(raw.get(source)) is int:
            result[target] = raw[source]
    for source, target in [('salePrice', 'sale_price_raw'), ('settleAmount', 'settle_amount_raw'), ('buyerAmount', 'buyer_amount_raw')]:
        if type(raw.get(source)) in {int, float, str}:
            try:
                number = Decimal(str(raw[source]))
                if number.is_finite():
                    result[target] = str(number)
            except InvalidOperation:
                pass
    return result


class TaobaoConnector:
    def __init__(self, transport, *, max_requests=100, deadline_seconds=180, clock=None):
        if getattr(transport, 'is_mock', False) is not True:
            raise ValueError('only synthetic transport is supported')
        if type(max_requests) is not int or max_requests < 1 or type(deadline_seconds) not in {int, float} or not math.isfinite(deadline_seconds) or deadline_seconds <= 0:
            raise ValueError('invalid request budget/deadline')
        self.transport, self.max_requests = transport, max_requests
        self.deadline_seconds, self.clock = deadline_seconds, clock or time.monotonic

    def fetch_snapshot(self, account_id, poi_id, business_date, as_of):
        if isinstance(business_date, str):
            business_date = date.fromisoformat(business_date)
        if type(business_date) is not date or not isinstance(as_of, datetime) or as_of.utcoffset() is None:
            raise ValueError('business date and aware as_of required')
        if not isinstance(account_id, str) or not account_id or not isinstance(poi_id, str) or not poi_id.isdecimal() or int(poi_id) <= 0:
            raise ValueError('explicit account and numeric in-store shop binding required')
        requests, started = 0, self.clock()
        evidence = []
        coverage = {key: dict(quality='UNAVAILABLE', reason='账单及单券查询不覆盖全量支付、核销和售后', evidence_refs=[]) for key in ('orders', 'verifications', 'after_sales')}
        coverage['verifications']['count_quality'] = 'UNAVAILABLE'
        result = dict(platform='TAOBAO_SHANGOU_INSTORE', synthetic=True, contract_version=CONTRACT_VERSION,
                      business_date=business_date.isoformat(), as_of=as_of.isoformat(), products=[], bills=[], orders=[], verifications=[], after_sales=[], coverage=coverage, evidence=evidence)
        day_start = datetime.combine(business_date, datetime.min.time(), SHANGHAI)
        begin, end = int(day_start.timestamp() * 1000), int((day_start + timedelta(days=1)).timestamp() * 1000) - 1

        def pages(endpoint):
            nonlocal requests
            page, total, rows = 1, None, []
            while True:
                if self.clock() - started >= self.deadline_seconds:
                    raise TaobaoError('DEADLINE_EXCEEDED')
                if requests >= self.max_requests:
                    raise TaobaoError('REQUEST_BUDGET_EXCEEDED')
                products = endpoint == 'products'
                params = {'request': dict(shopId=int(poi_id), pageIndex=page, pageSize=2)} if products else {'pageQuery': dict(shopId=int(poi_id), beginBillDate=begin, endBillDate=end, page=dict(pageNo=page, pageSize=2))}
                path = PRODUCTS_PATH if products else BILLS_PATH
                requests += 1
                payload = self.transport.request('POST', path, params, account_id=account_id, poi_id=poi_id)
                if self.clock() - started >= self.deadline_seconds:
                    raise TaobaoError('DEADLINE_EXCEEDED')
                if not isinstance(payload, dict) or payload.get('error') is not None or not isinstance(payload.get('result'), dict):
                    raise TaobaoError('PLATFORM_ERROR_OR_INVALID_RESPONSE')
                evidence.append(dict(id=f'taobao:{len(evidence)+1}', method='POST', path=path, params=params, synthetic=True, contract_version=CONTRACT_VERSION))
                data = payload['result']
                batch, current = data.get('couponItemList' if products else 'values'), data.get('total' if products else 'count')
                if not isinstance(batch, list) or len(batch) > 2 or type(current) is not int or current < 0 or (total is not None and current != total):
                    raise TaobaoError('INVALID_PAGINATION')
                total = current
                rows.extend(batch)
                if len(rows) > total or (len(rows) < total and not batch):
                    raise TaobaoError('INCOMPLETE_PAGINATION')
                if len(rows) == total:
                    return rows
                page += 1

        for endpoint in ('products', 'bills'):
            start = len(evidence)
            try:
                raw = pages(endpoint)
                normalized = [_product(row) if endpoint == 'products' else _bill(row, account_id, poi_id) for row in raw]
                valid = [row for row in normalized if row is not None]
                if endpoint == 'products':
                    ids = [p['platform_product_id'] for p in valid]
                    if len(set(ids)) != len(ids):
                        raise TaobaoError('DUPLICATE_PRODUCT_PAGE')
                    partial = len(valid) != len(raw) or any(p['issues'] for p in valid)
                    coverage[endpoint] = dict(quality='PARTIAL' if partial else 'COMPLETE', reason='部分商品缺字段' if partial else '门店关联商品完整分页')
                else:
                    unique = {(b['ticket_digest'], b['platform_use_trans_id'], b['order_sub_type']): b for b in valid}
                    valid = list(unique.values())
                    coverage[endpoint] = dict(quality='PARTIAL', reason='仅账期结算和退结算明细；金额单位未确认；非支付日/消费日全量数据', excluded_record_count=sum(row is None for row in normalized), begin_bill_date_ms=begin, end_bill_date_ms=end)
                result[endpoint] = valid
            except TaobaoError as error:
                coverage[endpoint] = dict(quality='UNAVAILABLE', reason=str(error))
            coverage[endpoint]['evidence_refs'] = [e['id'] for e in evidence[start:]]
        return result
