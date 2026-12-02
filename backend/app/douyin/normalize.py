"""Map documented units and IDs without guessing missing facts."""

from copy import deepcopy
from datetime import datetime, timezone


def identifier(value):
    return str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value) else None


def integer(value):
    return value if type(value) is int else None


def timestamp(value):
    if type(value) is not int or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def mapping(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def normalize_product(raw, evidence_ref):
    product, sku = mapping(raw.get('product')), mapping(raw.get('sku'))
    supported = product.get('product_type') == 1 and product.get('biz_line') == 1
    issues = []
    if not identifier(product.get('product_id')):
        issues.append('missing_product_id')
    if not supported:
        issues.append('unsupported_product_type')
    return {
        'platform_product_id': identifier(product.get('product_id')),
        'platform_sku_id': identifier(sku.get('sku_id')),
        'name': product.get('product_name'), 'product_name': product.get('product_name'),
        'product_type_raw': product.get('product_type'), 'online_status_raw': raw.get('online_status'),
        'reference_price_fen': None, 'price_reason': '商品金额单位未验收，使用老板确认参考价',
        'support_status': 'SUPPORTED' if supported and sku.get('sku_id') else 'NEEDS_INPUT' if supported else 'UNSUPPORTED',
        'missing_sku': not bool(sku.get('sku_id')),
        'issues': issues, 'evidence_refs': [evidence_ref], 'raw': deepcopy(raw),
    }


def normalize_order(raw, evidence_ref, account_id, supported_product_ids):
    status, paid_amount = integer(raw.get('order_status')), integer(raw.get('pay_amount'))
    paid_at, updated_at = timestamp(raw.get('pay_time')), timestamp(raw.get('update_order_time'))
    merchant = mapping(raw.get('merchant_info'))
    products = raw.get('products')
    issues = []
    if not identifier(raw.get('order_id')):
        issues.append('missing_order_id')
    if identifier(merchant.get('account_id')) != account_id:
        issues.append('account_scope_mismatch')
    if status not in {0, 1, 100, 101, 150, 200, 201}:
        issues.append('unsupported_order_status')
    if raw.get('order_type') != 21:
        issues.append('unsupported_order_type')
    if not isinstance(products, list) or not products:
        issues.append('missing_order_products')
    elif any(not isinstance(p, dict) or identifier(p.get('product_id')) not in supported_product_ids for p in products):
        issues.append('unsupported_order_product')
    if raw.get('certificate') is not None and (not isinstance(raw['certificate'], list) or any(not isinstance(c, dict) for c in raw['certificate'])):
        issues.append('invalid_certificate_structure')
    if status in {1, 200, 201}:
        if paid_at is None:
            issues.append('missing_pay_time')
        if paid_amount is None:
            issues.append('missing_pay_amount')
        elif paid_amount < 0:
            issues.append('invalid_pay_amount')
    elif paid_at is not None and status == 100:
        issues.append('contradictory_unpaid_order')
    return {
        'platform_order_id': identifier(raw.get('order_id')),
        'platform_account_id': identifier(merchant.get('account_id')),
        'status_raw': status, 'order_type_raw': raw.get('order_type'),
        'normalized_status': 'PAID' if status in {1, 200, 201} and not issues else 'UNPAID' if status == 100 and not issues else 'UNSUPPORTED',
        'paid_amount_fen': paid_amount, 'paid_at': paid_at,
        'created_at_platform': timestamp(raw.get('create_order_time')),
        'updated_at_platform': updated_at, 'platform_updated_at': updated_at,
        'quantity': integer(raw.get('count')),
        'products': [{'platform_product_id': identifier(p.get('product_id')), 'platform_sku_id': identifier(p.get('sku_id')), 'quantity': integer(p.get('num')), 'name': p.get('product_name')} for p in objects(products)],
        'certificates': [{'platform_certificate_id': identifier(c.get('certificate_id')), 'status_raw': c.get('item_status')} for c in objects(raw.get('certificate'))],
        'issues': issues, 'evidence_refs': [evidence_ref], 'raw': deepcopy(raw),
    }


def normalize_verification(raw, evidence_ref, account_id, poi_id):
    sku = mapping(raw.get('sku'))
    status, amount = integer(raw.get('status')), integer(mapping(raw.get('amount')).get('pay_amount'))
    issues = []
    if not identifier(raw.get('verify_id')):
        issues.append('missing_verify_id')
    if not timestamp(raw.get('verify_time')):
        issues.append('missing_verify_time')
    if status not in {1, 2}:
        issues.append('unsupported_verify_status')
    if raw.get('verify_type') not in {1, 2, 3, 4, 5, 7, 8}:
        issues.append('unsupported_verify_type')
    if identifier(sku.get('account_id')) != account_id:
        issues.append('account_scope_mismatch')
    if status == 1 and (amount is None or amount < 0):
        issues.append('missing_verify_amount')
    return {
        'platform_verify_id': identifier(raw.get('verify_id')),
        'platform_certificate_id': identifier(raw.get('certificate_id')),
        'platform_product_id': identifier(sku.get('product_id')),
        'platform_sku_id': identifier(sku.get('sku_id')),
        'platform_account_id': identifier(sku.get('account_id')), 'platform_poi_id': poi_id,
        'status_raw': status,
        'effective_status': 'VERIFIED' if status == 1 else 'CANCELED' if status == 2 else 'UNSUPPORTED',
        'amount_fen': amount, 'verified_at': timestamp(raw.get('verify_time')),
        'issues': issues, 'evidence_refs': [evidence_ref], 'raw': deepcopy(raw),
    }


def normalize_after_sale(raw, evidence_ref, business_date, successful_window, date_verified):
    status = integer(raw.get('status'))
    issues = []
    if not identifier(raw.get('after_sale_id')):
        issues.append('missing_after_sale_id')
    if status not in {9, 10, 20, 25, 30, 40, 50, 59}:
        issues.append('unsupported_after_sale_status')
    if successful_window and status != 50:
        issues.append('refund_status_does_not_match_query')
    return {
        'platform_after_sale_id': identifier(raw.get('after_sale_id')),
        'platform_order_id': identifier(raw.get('order_id')), 'status_raw': status,
        'normalized_status': 'SUCCESS' if status == 50 else 'PENDING' if status in {9, 10, 20, 30} else 'CLOSED' if status in {25, 40, 59} else 'UNSUPPORTED',
        'completed_business_date': business_date.isoformat() if status == 50 and successful_window and date_verified else None,
        'date_basis': 'request_refund_done_window' if successful_window else 'request_create_order_window',
        'date_filter_verified': date_verified, 'amount_fen': None,
        'refund_items': [{'platform_refund_id': identifier(r.get('refund_id')), 'platform_certificate_id': identifier(r.get('certificate_id')), 'status_raw': r.get('refund_status')} for r in objects(raw.get('refund_info_list'))],
        'issues': issues, 'evidence_refs': [evidence_ref], 'raw': deepcopy(raw),
    }
