"""Aggregate matching daily records, preserving unknown values and common coverage."""
from collections import defaultdict
from datetime import timedelta

from .schemas import FIELDS

MAX_SAFE_INTEGER = 9_007_199_254_740_991
DEFINITIONS = {
    "paid_gmv_fen": "按支付日汇总支付成功金额，包含后续发生退款的原支付事实。",
    "paid_order_count": "按支付日归属的支付成功去重订单数。",
    "refund_amount_fen": "按退款成功日汇总的退款金额，可包含往期订单，不从支付事实中抹去。",
    "refund_order_count": "按退款成功日统计的去重退款订单数，可能来自往期支付订单。",
    "paid_cohort_refund_order_count": "本支付日订单中截至报表时间已发生成功退款的去重订单数，与支付订单为同一批次。",
    "verification_amount_fen": "按核销发生日汇总有效履约金额，排除撤销核销，不等于结算到账。",
    "verification_count": "按核销日统计有效核销次数，不与支付订单数混作同一批订单。",
    "ad_spend_fen": "按经营日汇总的广告与推广投放费用。",
    "ad_attributed_gmv_fen": "由投放报表明确归因的支付金额，须使用相同归因窗口并排除跨渠道重复归因。",
    "platform_fee_fen": "当日归属的平台佣金、技术服务费等费用，实际计费口径由报表提供。",
    "fulfillment_cost_fen": "当日履约对应的商品、耗材、服务人工等直接成本。",
    "other_cost_fen": "当日归属的其他经营费用，不与已列投放、平台及履约成本重复。",
    "exposure_count": "来源报表的曝光次数，跨平台相加为次数合计，不是去重人数。",
    "visit_count": "来源报表的访问次数，跨平台相加为次数合计，不是去重人数。",
    "new_customer_count": "各平台按相同统计窗口提供的新客人数，跨平台未做身份去重。",
    "returning_customer_count": "各平台按相同统计窗口提供的老客人数，跨平台未做身份去重。",
    "refund_rate_bps": "同批支付订单中已成功退款的订单数 ÷ 同批支付订单数；仅使用两项均已采集的记录加权计算。",
    "refund_amount_ratio_bps": "退款日金额 ÷ 支付日金额，是期间现金流比例，可超过 100%，不代表同批订单退款概率。",
    "net_inflow_fen": "本期支付金额减本期退款成功金额，是支付退款净流入，不是平台结算收入或利润。",
    "average_order_fen": "支付金额 ÷ 支付订单数，按共同覆盖记录加权计算。",
    "roas_x100": "明确归因支付金额 ÷ 投放费用，即广告支出回报倍数 ROAS，不是利润投资回报率。",
    "contribution_profit_fen": "有效核销金额减履约成本、平台费用、投放费用及其他已列费用；未扣未列成本、税费或核对结算，不是会计净利润。",
    "contribution_margin_bps": "已列费用后贡献 ÷ 对应有效核销金额，仅计算所需成本均已采集的记录。",
    "repeat_customer_rate_bps": "来源老客人数 ÷ 新客与老客人数合计，是来源记录加权占比，不是跨平台去重的真实复购率。",
    "total_expense_fen": "履约成本、平台费用、投放费用和其他费用之和，仅计算四类费用均有数值的记录。",
}


def round_ratio(numerator, denominator, multiplier):
    if denominator == 0:
        return None
    absolute = (abs(numerator) * multiplier * 2 + abs(denominator)) // (2 * abs(denominator))
    return absolute if numerator * denominator >= 0 else -absolute


def aggregate(rows):
    total = len(rows)

    def metric(key, dependencies, operation, unit):
        covered = [row for row in rows if all(row.get(field) is not None for field in dependencies)]
        value = operation(covered) if covered else None
        if value is not None and abs(value) > MAX_SAFE_INTEGER:
            raise ValueError("汇总结果超出安全计算范围，请缩小日期或门店范围")
        partial_source = any(any(field in row.get("_partial_fields", ()) for field in dependencies) for row in covered)
        quality = "UNAVAILABLE" if value is None else "PARTIAL" if len(covered) < total or partial_source else "COMPLETE"
        return {"value": value, "quality": quality, "covered_rows": len(covered), "total_rows": total,
                "definition": DEFINITIONS[key], "unit": unit}

    result = {field: metric(field, (field,), lambda known, field=field: sum(row[field] for row in known),
                            "fen" if field.endswith("_fen") else "count") for field in FIELDS}

    def ratio(key, numerator, denominator, multiplier=10000, unit="bps"):
        result[key] = metric(key, (numerator, denominator),
            lambda known: round_ratio(sum(row[numerator] for row in known), sum(row[denominator] for row in known), multiplier), unit)

    ratio("refund_rate_bps", "paid_cohort_refund_order_count", "paid_order_count")
    ratio("refund_amount_ratio_bps", "refund_amount_fen", "paid_gmv_fen")
    ratio("average_order_fen", "paid_gmv_fen", "paid_order_count", 1, "fen")
    ratio("roas_x100", "ad_attributed_gmv_fen", "ad_spend_fen", 100, "multiple")
    result["net_inflow_fen"] = metric("net_inflow_fen", ("paid_gmv_fen", "refund_amount_fen"),
        lambda known: sum(row["paid_gmv_fen"] - row["refund_amount_fen"] for row in known), "fen")
    expenses = ("fulfillment_cost_fen", "platform_fee_fen", "ad_spend_fen", "other_cost_fen")
    result["total_expense_fen"] = metric("total_expense_fen", expenses,
        lambda known: sum(sum(row[field] for field in expenses) for row in known), "fen")
    profit_dependencies = ("verification_amount_fen", *expenses)

    def profit(known):
        return sum(row["verification_amount_fen"] - sum(row[field] for field in expenses) for row in known)

    result["contribution_profit_fen"] = metric("contribution_profit_fen", profit_dependencies, profit, "fen")
    result["contribution_margin_bps"] = metric("contribution_margin_bps", profit_dependencies,
        lambda known: round_ratio(profit(known), sum(row["verification_amount_fen"] for row in known), 10000), "bps")
    customer_fields = ("new_customer_count", "returning_customer_count")
    result["repeat_customer_rate_bps"] = metric("repeat_customer_rate_bps", customer_fields,
        lambda known: round_ratio(sum(row["returning_customer_count"] for row in known),
                                  sum(row["new_customer_count"] + row["returning_customer_count"] for row in known), 10000), "bps")
    return result


def period_grid(rows, start, end, series):
    """A missing daily slot stays unknown; it is never filled with a zero."""
    by_key = {(row["outlet"], row["platform"], row["business_date"]): row for row in rows}
    result = []
    day = start
    while day <= end:
        for outlet, platform, industry in series:
            row = by_key.get((outlet, platform, day.isoformat()))
            result.append(row if row is not None else {"business_date": day.isoformat(), "outlet": outlet,
                "platform": platform, "industry": industry, "_missing": True})
        day += timedelta(days=1)
    return result


def grouped(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return groups
