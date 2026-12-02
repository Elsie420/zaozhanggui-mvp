"""Integer-fen reconciliation and exact bounded search for cost-based prices."""
from decimal import Decimal, ROUND_HALF_UP, localcontext

from .schemas import Calculation, MAX_MONEY_FEN, WorksheetInput

RULE_VERSION = "package-costing.v1"


def _round_ratio(numerator, denominator):
    with localcontext() as context:
        context.prec = 64
        return int((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _margin(profit, receipt):
    return _round_ratio(profit * 10000, receipt) if receipt else None


def _fee_amount(base, rate, fixed):
    # Exact integer equivalent of Decimal half-up for nonnegative fee lines.
    return (base * rate + 5000) // 10000 + fixed


def _ceil_div(numerator, denominator):
    return -(-numerator // denominator)


def _price_solution(data, fees, cost_numerator, cost_denominator, target):
    discount, subsidy = data.merchant_discount_fen, data.platform_subsidy_fen
    receipt_offset = subsidy - discount
    offsets = {"sale_price": 0, "customer_paid": -discount, "merchant_receivable": receipt_offset}
    terms = [(row.rate_bps, offsets[row.basis]) for row in fees if row.rate_bps]
    fixed = sum(row.fixed_fen for row in fees)
    factor = 10000 - target
    slope = (factor - sum(rate for rate, _ in terms)) * cost_denominator
    intercept = (10000 * (cost_numerator + fixed * cost_denominator)
                 + (sum(rate * offset for rate, offset in terms) - factor * receipt_offset) * cost_denominator)
    error = 5000 * len(terms) * cost_denominator
    minimum = discount + (1 if target > 0 and subsidy == 0 else 0)
    maximum = MAX_MONEY_FEN
    if minimum > maximum:
        return None, "limit"

    def score(price):
        receipt = price + receipt_offset
        charged = fixed + sum((rate * (price + offset) + 5000) // 10000 for rate, offset in terms)
        return factor * receipt * cost_denominator - 10000 * (cost_numerator + charged * cost_denominator)

    if score(minimum) >= 0:
        return minimum, None
    # Each rounded rate contributes at most half a fen of error. Scan every
    # potentially earliest solution; rounded fee sums need not be monotonic.
    if slope > 0:
        start = max(minimum + 1, _ceil_div(intercept - error, slope))
        guaranteed = _ceil_div(intercept + error, slope)
        end = min(maximum, max(start, guaranteed))
    elif slope < 0:
        start = minimum + 1
        end = min(maximum, (intercept - error) // slope)
    else:
        if intercept > error:
            return None, "impossible"
        # Integer bps roundings repeat after 10,000 fen when net slope is zero.
        start, end = minimum + 1, min(maximum, minimum + 9999)
    if end - start >= 10000:
        best = None
        # At the same residue modulo 10,000, rounding is identical and score
        # changes by exactly slope * 10,000. Solve whole cycles per residue.
        for price in range(start, start + 10000):
            value = score(price)
            if value < 0:
                if slope <= 0:
                    continue
                price += _ceil_div(-value, slope * 10000) * 10000
            if price <= end and (best is None or price < best):
                best = price
        if best is not None:
            return best, None
    else:
        for price in range(start, end + 1):
            if score(price) >= 0:
                return price, None
    if slope > 0:
        return None, "limit"
    return None, "impossible"


def calculate(data: WorksheetInput | dict) -> dict:
    data = data if isinstance(data, WorksheetInput) else WorksheetInput.model_validate(data)
    ingredients = [{"id": row.id, "cost_fen": row.cost_fen} for row in data.ingredients]
    ingredient_total = sum(row["cost_fen"] for row in ingredients)
    variable_total = sum(row.amount_fen for row in data.variable_costs)
    direct = ingredient_total + variable_total
    overhead = sum(row.monthly_cost_fen for row in data.overheads)
    allocated = _round_ratio(overhead, data.monthly_volume) if data.monthly_volume else (0 if overhead == 0 else None)
    paid = data.sale_price_fen - data.merchant_discount_fen
    receipt = paid + data.platform_subsidy_fen
    warnings = []

    def warn(code, message, *, blocking=False, platform=None):
        item = {"code": code, "message": message, "blocking": blocking}
        if platform is not None:
            item["platform"] = platform
        warnings.append(item)

    if data.data_source == "example":
        warn("EXAMPLE_DATA", "当前使用示例数据，请替换为本店实际成本后再确认", blocking=True)
    if not data.costs_reviewed:
        warn("COSTS_NOT_REVIEWED", "请核对食材、每份变动成本和月度费用", blocking=True)
    if not data.ingredients:
        warn("INGREDIENTS_MISSING", "尚未填写食材明细，请补充实际用料成本", blocking=True)
    if allocated is None:
        warn("OVERHEAD_ALLOCATION_REQUIRED", "已填写月度费用，请补充预计月核销份数后计算分摊、保本价与目标价", blocking=True)
    elif data.monthly_volume is None:
        warn("MONTHLY_VOLUME_UNKNOWN", "未填写预计月核销份数，不能计算月度预计收益")
    if data.monthly_volume and overhead % data.monthly_volume:
        warn("OVERHEAD_ROUNDING", "每份分摊金额已四舍五入，保本价/目标价和月度收益按未舍入的月度费用计算")

    channels, price_cache = [], {}
    bases = {"sale_price": data.sale_price_fen, "customer_paid": paid, "merchant_receivable": receipt}
    for channel in data.channels:
        platform = channel.platform
        selected = platform == data.selected_platform
        if not channel.rates_reviewed:
            warn("RATES_NOT_REVIEWED", "请核对该渠道全部扣费项目；零费率也需确认", blocking=selected, platform=platform)
        if sum(row.rate_bps for row in channel.fees) >= 10000:
            warn("HIGH_TOTAL_RATE", "各项费率合计达到或超过 100%；不同基数的实际扣费仍按明细计算", platform=platform)
        fee_lines = [{"id": row.id, "basis_fen": bases[row.basis],
                      "amount_fen": _fee_amount(bases[row.basis], row.rate_bps, row.fixed_fen)} for row in channel.fees]
        fees = sum(row["amount_fen"] for row in fee_lines)
        settlement = receipt - fees
        gross = receipt - direct
        contribution = settlement - direct
        estimated = contribution - allocated if allocated is not None else None
        if receipt == 0:
            warn("ZERO_RECEIPTS", "商家应收为零，利润率没有定义，请查看金额而非百分比", platform=platform)
        if gross < 0:
            warn("PRODUCT_LOSS", "直接成本已超过商家应收，商品毛利为负", platform=platform)
        if contribution < 0:
            warn("CONTRIBUTION_LOSS", "扣除渠道费用后每份贡献利润为负；可作为已核实的引流方案保存", platform=platform)
        if estimated is not None and estimated < 0:
            warn("ESTIMATED_LOSS", "分摊月度费用后每份经营收益预计为负，此项不是会计净利润", platform=platform)
        volume = _ceil_div(overhead, contribution) if contribution > 0 else None
        if volume is None:
            warn("BREAK_EVEN_VOLUME_UNAVAILABLE", "每份贡献利润不为正，无法通过增加销量覆盖月度费用", platform=platform)

        prices = {}
        for field, target, label in (("break_even_price_fen", 0, "保本价"),
                                     ("target_price_fen", data.target_margin_bps, "目标价")):
            if allocated is None:
                price, reason = None, "allocation"
            else:
                signature = (tuple((row.rate_bps, row.fixed_fen, row.basis) for row in channel.fees), target)
                if signature not in price_cache:
                    denominator = data.monthly_volume if overhead else 1
                    numerator = direct * denominator + overhead
                    price_cache[signature] = _price_solution(data, channel.fees, numerator, denominator, target)
                price, reason = price_cache[signature]
            prices[field] = price
            if price is None:
                explanations = {
                    "allocation": "缺少预计月核销份数，尚不能计入月度费用分摊",
                    "limit": "在允许的售价范围内找不到满足全部成本、逐项扣费及利润率目标的价格",
                    "impossible": "当前成本、优惠、补贴和扣费组合没有满足目标的售价",
                }
                warn("BREAK_EVEN_PRICE_UNAVAILABLE" if target == 0 and field == "break_even_price_fen" else "TARGET_PRICE_UNAVAILABLE",
                     label + "不可用：" + explanations[reason], platform=platform)
        channels.append({"platform": platform, "fee_lines": fee_lines, "fee_total_fen": fees,
            "settlement_fen": settlement, "product_gross_profit_fen": gross,
            "product_gross_margin_bps": _margin(gross, receipt), "contribution_profit_fen": contribution,
            "contribution_margin_bps": _margin(contribution, receipt), "estimated_profit_fen": estimated,
            "estimated_margin_bps": _margin(estimated, receipt) if estimated is not None else None,
            "monthly_estimated_profit_fen": contribution * data.monthly_volume - overhead if data.monthly_volume else None,
            "break_even_volume": volume, **prices})
    result = {"rule_version": RULE_VERSION, "customer_paid_fen": paid, "merchant_receivable_fen": receipt,
        "ingredient_total_fen": ingredient_total, "variable_total_fen": variable_total, "direct_cost_fen": direct,
        "monthly_overhead_fen": overhead, "allocated_overhead_fen": allocated,
        "ingredient_lines": ingredients, "channels": channels, "warnings": warnings}
    return Calculation.model_validate(result).model_dump(mode="json", exclude_none=False, exclude_unset=True)
