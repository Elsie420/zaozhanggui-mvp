"""Deterministic rolling examples, kept wholly separate from merchant records."""
from datetime import timedelta
from hashlib import sha256

OUTLETS = (
    ("人民路店 · 示例", "CATERING", ("DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"), 9500),
    ("万象城店 · 示例", "CATERING", ("DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"), 13800),
    ("大学城店 · 示例", "CATERING", ("DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"), 6900),
)


def sample_rows(end):
    result = []
    for offset in range(89, -1, -1):
        day = end - timedelta(days=offset)
        for outlet_index, (outlet, industry, platforms, price) in enumerate(OUTLETS):
            for platform_index, platform in enumerate(platforms):
                seed = int.from_bytes(sha256(f"{day}:{outlet}:{platform}".encode()).digest()[:8], "big")
                weekend = day.weekday() >= 5
                orders = 15 + seed % 35 + (15 if weekend else 0) + (89 - offset) // 15
                gmv = orders * (price + (seed % 15 - 7) * 100)
                refunds = max(0, (orders * (2 + seed % 6)) // 100)
                daily_refunds = refunds + (2 if seed % 11 == 0 else 0)
                refund_amount = daily_refunds * price
                verification = gmv * (68 + seed % 18) // 100
                spend = (gmv * (5 + seed % 8) // 100) + (gmv // 2 if seed % 23 == 0 else 0)
                fee = verification * (3 + platform_index) // 100
                cost = verification * (43 + outlet_index * 3) // 100
                other = 18000 + seed % 12000
                new = orders * (65 + seed % 15) // 100
                result.append({"business_date": day.isoformat(), "outlet": outlet, "industry": industry,
                    "platform": platform, "paid_gmv_fen": gmv, "paid_order_count": orders,
                    "refund_amount_fen": refund_amount, "refund_order_count": daily_refunds,
                    "paid_cohort_refund_order_count": refunds, "verification_amount_fen": verification,
                    "verification_count": orders * (70 + seed % 15) // 100,
                    "ad_spend_fen": spend, "ad_attributed_gmv_fen": spend * (160 + seed % 250) // 100,
                    "platform_fee_fen": fee, "fulfillment_cost_fen": cost, "other_cost_fen": other,
                    "exposure_count": orders * (330 + seed % 100), "visit_count": orders * (10 + seed % 12),
                    "new_customer_count": new, "returning_customer_count": orders - new,
                    "_source": "EXAMPLE", "_as_of": None})
    return result
