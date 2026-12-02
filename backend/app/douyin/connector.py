"""Shared request assembly, paging, errors and normalization for both transports."""

import random
import time
from copy import deepcopy
from datetime import datetime, time as day_time, timedelta, timezone

from .contracts import CONTRACT_VERSION, DouyinError, PATHS, parse_error
from .normalize import normalize_after_sale, normalize_order, normalize_product, normalize_verification

SHANGHAI = timezone(timedelta(hours=8))


class DouyinConnector:
    def __init__(self, transport, *, deadline_seconds=180, max_requests=200, sleeper=time.sleep, clock=time.monotonic,
                 on_page=None, on_call_start=None, on_call_end=None):
        self.transport = transport
        self.deadline_seconds, self.max_requests = deadline_seconds, max_requests
        self.sleeper, self.clock = sleeper, clock
        self.on_page, self.on_call_start, self.on_call_end = on_page, on_call_start, on_call_end

    def fetch_snapshot(self, account_id, poi_id, business_date, as_of):
        try:
            return self._fetch_snapshot(account_id, poi_id, business_date, as_of)
        except _CallbackFailure as failure:
            # A caller's fencing/transaction error is never a provider outage,
            # even when the caller happens to raise DouyinError itself.
            raise failure.error from None

    @staticmethod
    def _callback(callback, *args, **kwargs):
        if callback is None:
            return None
        try:
            return callback(*args, **kwargs)
        except Exception as exc:
            raise _CallbackFailure(exc) from exc

    def _fetch_snapshot(self, account_id, poi_id, business_date, as_of):
        if not isinstance(account_id, str) or not isinstance(poi_id, str) or not account_id or not poi_id:
            raise ValueError('账户和门店 ID 必须是非空字符串')
        if as_of.tzinfo is None:
            raise ValueError('as_of 必须带时区')
        start = datetime.combine(business_date, day_time.min, SHANGHAI)
        end = min(start + timedelta(days=1), as_of)
        if end <= start:
            raise ValueError('业务日开始时间必须早于 as_of')
        self._deadline = self.clock() + self.deadline_seconds
        self._calls, self._token_refreshed = 0, False
        self._evidence = []
        self._account, self._poi = account_id, poi_id
        self._business_date, self._as_of = business_date, as_of
        self._start, self._end = int(start.timestamp()), int(end.timestamp())
        result = {'products': [], 'orders': [], 'verifications': [], 'after_sales': [], 'coverage': {}, 'evidence': self._evidence,
                  'business_date': business_date.isoformat(), 'as_of': as_of.isoformat(), 'contract_version': CONTRACT_VERSION}
        try:
            shops = self._pages('shops', {'account_id': account_id, 'page': 1, 'size': 50}, 'pois')
            if len(shops) != 1:
                raise DouyinError('SCOPE_UNSUPPORTED', '仅支持独立单店账户，门店范围未匹配')
            raw = shops[0][0]
            shop, account = raw.get('poi') or {}, raw.get('root_account') or raw.get('account') or {}
            if str(shop.get('poi_id')) != poi_id or str(account.get('account_id')) != account_id or account.get('account_type') != 'Shop':
                raise DouyinError('SCOPE_UNSUPPORTED', '独立单店账户及绑定门店尚未核实')
            result['coverage']['shops'] = self._coverage(shops)
        except DouyinError as exc:
            for key in ('shops', 'products', 'orders', 'verifications', 'after_sales'):
                result['coverage'][key] = self._failure(exc)
            return result

        jobs = [('products', self._fetch_products), ('orders', lambda: self._fetch_orders(result['products'])), ('verifications', self._fetch_verifications), ('after_sales', self._fetch_after_sales)]
        for key, obtain in jobs:
            first_evidence = len(self._evidence)
            try:
                records, coverage = obtain()
                result[key], result['coverage'][key] = records, coverage
            except DouyinError as exc:
                result['coverage'][key] = self._failure(exc)
            result['coverage'][key]['evidence_refs'] = [e['id'] for e in self._evidence[first_evidence:]]
        return result

    def _failure(self, exc):
        return {'quality': 'UNAVAILABLE', 'pages': 0, 'reason': str(exc), 'error_class': exc.kind, 'error_code': exc.code, 'logid': exc.logid, 'evidence_refs': []}

    def _call(self, endpoint, query):
        retries = 0
        while True:
            if self.clock() >= self._deadline:
                raise DouyinError('DEADLINE_EXCEEDED', '达到任务总时限')
            if self._calls >= self.max_requests:
                raise DouyinError('CALL_BUDGET_EXCEEDED', '达到工具调用上限')
            self._calls += 1
            evidence = {'id': f'call-{self._calls}', 'endpoint': endpoint, 'method': 'GET', 'path': PATHS[endpoint], 'query': dict(query), 'observed_at': self._as_of.isoformat()}
            self._evidence.append(evidence)
            handle = self._callback(self.on_call_start, deepcopy(evidence))
            started, error = self.clock(), None
            try:
                response = self.transport.request('GET', PATHS[endpoint], query, deadline=self._deadline)
                evidence['http_status'] = response.status
                try:
                    payload = response.json()
                except DouyinError:
                    if response.status < 400:
                        raise
                    payload = {}
                evidence['logid'] = (payload.get('extra') or {}).get('logid') if isinstance(payload, dict) else None
                data = parse_error(payload, response.status, response.headers)
                if endpoint == 'products' and (not isinstance(payload.get('BaseResp'), dict) or type(payload['BaseResp'].get('StatusCode')) is not int):
                    raise DouyinError('INVALID_RESPONSE', '商品缺少有效 BaseResp 错误状态')
                evidence['success'] = True
                if endpoint == 'verifications' and data.get('records_v2'):
                    evidence['unsupported_records_v2'] = True
            except Exception as exc:
                error = exc
                evidence.update(success=False, error_class=exc.kind if isinstance(exc, DouyinError) else type(exc).__name__,
                                error_code=exc.code if isinstance(exc, DouyinError) else None,
                                logid=exc.logid if isinstance(exc, DouyinError) else None)
            evidence['duration_ms'] = max(0, round((self.clock() - started) * 1000))
            # Outside the provider catch: failed persistence cannot cause a GET retry.
            self._callback(self.on_call_end, deepcopy(evidence), handle)
            if error is None:
                return data, evidence['id']
            if not isinstance(error, DouyinError):
                raise error
            if error.kind == 'TOKEN_EXPIRED' and not self._token_refreshed:
                self._token_refreshed = True
                refresh = getattr(self.transport, 'refresh_token', None)
                if refresh:
                    refresh(deadline=self._deadline)
                    continue
            if not error.retryable or retries >= 2:
                raise error
            delay = max(error.retry_after or 0, (3, 10)[retries] + random.uniform(0, .25))
            if self.clock() + delay >= self._deadline:
                raise DouyinError('DEADLINE_EXCEEDED', '重试等待将超出任务时限') from error
            self.sleeper(delay)
            retries += 1

    def _pages(self, endpoint, initial, list_key):
        query, seen, records, page_count = dict(initial), set(), [], 0
        while True:
            data, evidence_ref = self._call(endpoint, query)
            batch = data.get(list_key)
            if not isinstance(batch, list) or any(not isinstance(item, dict) for item in batch):
                raise DouyinError('INVALID_RESPONSE', f'{endpoint} 缺少有效列表，不能视为空店')
            requested_size = query.get('count', query.get('page_size', query.get('size')))
            if len(batch) > requested_size:
                raise DouyinError('INVALID_PAGINATION', '返回列表超出请求页大小')
            terminal, next_query = False, dict(query)
            if endpoint in {'products', 'refunds'}:
                cursor_key = 'next_cursor' if endpoint == 'products' else 'cursor'
                if type(data.get('has_more')) is not bool or not isinstance(data.get(cursor_key), str):
                    raise DouyinError('INVALID_PAGINATION', '缺少分页终止依据')
                if not data['has_more']:
                    terminal = True
                else:
                    cursor = data[cursor_key]
                    if not batch or not cursor or cursor == query.get('cursor') or cursor in seen:
                        raise DouyinError('PAGINATION_LOOP', '游标未推进或空页声称仍有数据')
                    seen.add(cursor)
                    next_query['cursor'] = cursor
            elif endpoint in {'shops', 'orders'}:
                page = data.get('page') if endpoint == 'orders' else data
                total = page.get('total') if isinstance(page, dict) else None
                if type(total) is not int or total < 0:
                    raise DouyinError('INVALID_PAGINATION', '缺少可信分页总数')
                size_key, number_key = ('page_size', 'page_num') if endpoint == 'orders' else ('size', 'page')
                if endpoint == 'orders':
                    if page.get('page_num') != query[number_key] or page.get('page_size') != query[size_key]:
                        raise DouyinError('INVALID_PAGINATION', '返回页码与请求不一致')
                    if total > 10000:
                        raise DouyinError('ORDER_WINDOW_TOO_LARGE', '订单查询窗超过10000条，必须拆分时间窗')
                rows_seen = len(records) + len(batch)
                if rows_seen >= total:
                    if rows_seen > total:
                        raise DouyinError('INVALID_PAGINATION', '列表数量超过声明总数')
                    terminal = True
                else:
                    if not batch or len(batch) < query[size_key]:
                        raise DouyinError('INVALID_PAGINATION', '总数尚未覆盖而分页提前结束')
                    next_query[number_key] += 1
            else:
                if type(data.get('total')) is not int or data['total'] < 0:
                    raise DouyinError('INVALID_PAGINATION', '核销缺少可信总数')
                if len(batch) < query['size']:
                    if len(records) + len(batch) < data['total']:
                        raise DouyinError('INVALID_PAGINATION', '核销记录提前结束')
                    terminal = True
                else:
                    cursor = batch[-1].get('cursor')
                    if not isinstance(cursor, str) or not cursor or cursor == query.get('cursor') or cursor in seen:
                        raise DouyinError('PAGINATION_LOOP', '核销末条游标未推进')
                    seen.add(cursor)
                    next_query['cursor'] = cursor
            page_count += 1
            records.extend((item, evidence_ref) for item in batch)
            self._callback(self.on_page, endpoint=endpoint, query=deepcopy(query), raw_batch=deepcopy(batch),
                           evidence_ref=evidence_ref, page_count=page_count, terminal=terminal,
                           next_query=None if terminal else deepcopy(next_query))
            if terminal:
                break
            query = next_query
        return _PagedRecords(records, page_count)

    def _coverage(self, pages, records=None):
        issues = [issue for record in records or [] for issue in record.get('issues', [])]
        coverage = {'quality': 'PARTIAL' if issues else 'COMPLETE', 'pages': pages.pages, 'evidence_refs': list(dict.fromkeys(ref for _, ref in pages)), 'excluded_count': sum(bool(r.get('issues')) for r in records or [])}
        if issues:
            coverage['reason'] = '部分记录缺字段、范围不符或暂不支持: ' + ', '.join(sorted(set(issues)))
        return coverage

    def _fetch_products(self):
        pages = self._pages('products', {'account_id': self._account, 'goods_query_type': 3, 'count': 1}, 'products')
        records = [normalize_product(raw, ref) for raw, ref in pages]
        records = self._dedupe(records, 'platform_product_id')
        return records, self._coverage(pages, records)

    def _fetch_orders(self, products):
        supported = {p['platform_product_id'] for p in products if p['support_status'] != 'UNSUPPORTED'}
        pages, normalized, count = [], [], 0
        for prefix in ('update_order', 'create_order'):
            query = {'account_id': self._account, 'page_num': 1, 'page_size': 3, f'{prefix}_start_time': self._start, f'{prefix}_end_time': int(self._as_of.timestamp())}
            chain = self._order_window(query)
            pages.extend(chain)
            count += chain.pages
            normalized.extend(normalize_order(raw, ref, self._account, supported) for raw, ref in chain)
        records = self._dedupe(normalized, 'platform_order_id', 'updated_at_platform')
        return records, self._coverage(_PagedRecords(pages, count), records)

    def _order_window(self, query):
        try:
            return self._pages('orders', query, 'orders')
        except DouyinError as exc:
            if exc.kind != 'ORDER_WINDOW_TOO_LARGE':
                raise
            prefix = 'update_order' if 'update_order_start_time' in query else 'create_order'
            start, end = query[f'{prefix}_start_time'], query[f'{prefix}_end_time']
            if end - start <= 1:
                raise DouyinError('ORDER_WINDOW_TOO_LARGE', '最小秒级窗仍超10000条，覆盖受阻') from exc
            midpoint = (start + end) // 2
            left = self._order_window({**query, f'{prefix}_end_time': midpoint})
            # Adjacent windows overlap one second, then IDs are deduplicated.
            right_start = midpoint - 1 if end - start > 3 else midpoint
            right = self._order_window({**query, f'{prefix}_start_time': right_start})
            return _PagedRecords([*left, *right], left.pages + right.pages)

    def _fetch_verifications(self):
        query = {'account_id': self._account, 'cursor': '0', 'size': 2, 'start_time': self._start, 'end_time': self._end, 'poi_ids': [self._poi]}
        pages = self._pages('verifications', query, 'records')
        records = self._dedupe([normalize_verification(raw, ref, self._account, self._poi) for raw, ref in pages], 'platform_verify_id')
        coverage = self._coverage(pages, records)
        coverage['count_quality'] = 'PARTIAL' if any(set(record['issues']) - {'missing_verify_amount'} for record in records) else 'COMPLETE'
        if any(e.get('unsupported_records_v2') for e in self._evidence if e['endpoint'] == 'verifications'):
            coverage.update(quality='PARTIAL', reason='通兑券 records_v2 不在本版普通券口径中')
            coverage['count_quality'] = 'PARTIAL'
        return records, coverage

    def _fetch_after_sales(self):
        verified = bool(getattr(self.transport, 'is_mock', False) or getattr(self.transport, 'refund_date_filter_verified', False))
        query = {'account_id': self._account, 'page_size': 1, 'cursor': '0', 'refund_status': 50, 'refund_done_start_time': self._start, 'refund_done_end_time': self._end}
        successes = self._pages('refunds', query, 'after_sale_order_list')
        normalized = [normalize_after_sale(raw, ref, self._business_date, True, verified) for raw, ref in successes]
        pending_query = {'account_id': self._account, 'page_size': 100, 'cursor': '0', 'refund_status': 10, 'create_order_start_time': self._start, 'create_order_end_time': self._end}
        try:
            pending = self._pages('refunds', pending_query, 'after_sale_order_list')
            normalized.extend(normalize_after_sale(raw, ref, self._business_date, False, verified) for raw, ref in pending)
            pending_quality = 'COMPLETE'
        except DouyinError:
            pending = _PagedRecords([], 0)
            pending_quality = 'UNAVAILABLE'
        records = self._dedupe(normalized, 'platform_after_sale_id')
        coverage = self._coverage(_PagedRecords([*successes, *pending], successes.pages + pending.pages), records)
        coverage.update(date_filter_verified=verified, pending_quality=pending_quality)
        if not verified:
            coverage.update(quality='UNAVAILABLE', reason='退款完成日期过滤边界尚未通过官方环境验收')
        return records, coverage

    @staticmethod
    def _dedupe(records, key, version=None):
        result, unidentified = {}, []
        for record in records:
            identity = record[key]
            if identity is None:
                unidentified.append(record)
                continue
            previous = result.get(identity)
            if previous is None or version is None or (record.get(version) or '') >= (previous.get(version) or ''):
                if previous is not None and version is not None and record.get(version) == previous.get(version) and record['raw'] != previous['raw']:
                    record['issues'] = list(set(record['issues'] + ['conflicting_platform_version']))
                result[identity] = record
        return [*result.values(), *unidentified]


class _PagedRecords(list):
    def __init__(self, records, pages):
        super().__init__(records)
        self.pages = pages


class _CallbackFailure(Exception):
    def __init__(self, error):
        self.error = error
