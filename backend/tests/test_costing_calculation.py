from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from time import monotonic

import pytest
from pydantic import ValidationError

from app.costing import WorksheetInput, calculate
from app.costing.schemas import MAX_MONEY_FEN, MAX_SAFE_INTEGER
from app.platforms.registry import PLATFORMS


def ingredient(identifier="rice", **changes):
    return {"id": identifier, "dish": "套餐", "name": "食材", "purchase_price_fen": 100,
            "purchase_quantity": "1", "purchase_unit": "portion", "usage_quantity": "1",
            "usage_unit": "portion", "yield_bps": 10000, **changes}


def worksheet(**changes):
    return {"name": "本店套餐", "note": "", "data_source": "merchant", "selected_platform": PLATFORMS[0],
        "sale_price_fen": 1000, "merchant_discount_fen": 0, "platform_subsidy_fen": 0,
        "target_margin_bps": 3000, "monthly_volume": 100, "costs_reviewed": True,
        "ingredients": [ingredient()], "variable_costs": [], "overheads": [],
        "channels": [{"platform": platform, "rates_reviewed": True, "fees": []} for platform in PLATFORMS], **changes}


def fee(identifier="commission", **changes):
    return {"id": identifier, "name": "平台佣金", "kind": "platform", "rate_bps": 1000,
            "fixed_fen": 0, "basis": "sale_price", **changes}


def channel(result, index=0):
    return result["channels"][index]


def manual_fee(price, data, rows):
    paid = price - data["merchant_discount_fen"]
    bases = {"sale_price": price, "customer_paid": paid, "merchant_receivable": paid + data["platform_subsidy_fen"]}
    return sum(int((Decimal(bases[row["basis"]]) * Decimal(row["rate_bps"]) / 10000)
                   .quantize(Decimal(1), rounding=ROUND_HALF_UP)) + row["fixed_fen"] for row in rows)


def test_hand_calculated_receipt_cost_fee_overhead_and_price_reconciliation():
    data = worksheet(sale_price_fen=4000, merchant_discount_fen=500, platform_subsidy_fen=200,
        monthly_volume=1000,
        ingredients=[ingredient("rice", purchase_price_fen=1000, purchase_unit="kg", usage_quantity="100", usage_unit="g", yield_bps=8000),
                     ingredient("fish", purchase_price_fen=600, purchase_quantity="2", purchase_unit="piece", usage_unit="piece")],
        variable_costs=[{"id": "packaging", "name": "餐盒", "category": "packaging", "amount_fen": 100},
                        {"id": "seasoning", "name": "调料", "category": "seasoning", "amount_fen": 25},
                        {"id": "labor", "name": "计件人工", "category": "labor", "amount_fen": 100},
                        {"id": "energy", "name": "燃气", "category": "energy", "amount_fen": 50},
                        {"id": "other", "name": "其他", "category": "other", "amount_fen": 25}],
        overheads=[{"id": "rent", "name": "房租", "monthly_cost_fen": 300000}])
    data["channels"][0]["fees"] = [fee("platform", rate_bps=1000),
        fee("influencer", kind="influencer", rate_bps=500, basis="customer_paid"),
        fee("payment", kind="payment", rate_bps=100, basis="merchant_receivable"),
        fee("tax", kind="tax", rate_bps=200, basis="merchant_receivable"),
        fee("fixed", kind="other", rate_bps=0, fixed_fen=15)]
    result = calculate(data)
    assert (result["customer_paid_fen"], result["merchant_receivable_fen"]) == (3500, 3700)
    assert result["ingredient_lines"] == [{"id": "rice", "cost_fen": 125}, {"id": "fish", "cost_fen": 300}]
    assert (result["ingredient_total_fen"], result["variable_total_fen"], result["direct_cost_fen"]) == (425, 300, 725)
    assert (result["monthly_overhead_fen"], result["allocated_overhead_fen"]) == (300000, 300)
    actual = channel(result)
    assert [row["amount_fen"] for row in actual["fee_lines"]] == [400, 175, 37, 74, 15]
    assert actual["fee_total_fen"] == 701 and actual["settlement_fen"] == 2999
    assert actual["product_gross_profit_fen"] == 2975
    assert result["merchant_receivable_fen"] - result["ingredient_total_fen"] == 3275
    assert actual["product_gross_margin_bps"] == 8041
    assert actual["contribution_profit_fen"] == 2274 and actual["contribution_margin_bps"] == 6146
    assert actual["estimated_profit_fen"] == 1974 and actual["estimated_margin_bps"] == 5335
    assert actual["monthly_estimated_profit_fen"] == 1974000 and actual["break_even_volume"] == 132
    assert actual["break_even_price_fen"] == 1593 and actual["target_price_fen"] == 2339
    assert not result["warnings"]


def test_unit_conversion_yield_and_each_half_fen_are_rounded_before_total():
    data = worksheet(ingredients=[ingredient("milk", purchase_price_fen=800, purchase_quantity="2", purchase_unit="l", usage_quantity="125", usage_unit="ml"),
        ingredient("half-1", purchase_price_fen=1, purchase_quantity="2", purchase_unit="g", usage_unit="g"),
        ingredient("half-2", purchase_price_fen=1, purchase_quantity="2", purchase_unit="g", usage_unit="g")])
    result = calculate(data)
    assert [row["cost_fen"] for row in result["ingredient_lines"]] == [50, 1, 1]
    assert result["ingredient_total_fen"] == 52
    data["ingredients"] = [ingredient("loss", purchase_price_fen=1000, purchase_unit="kg", usage_unit="g", usage_quantity="100", yield_bps=8000)]
    assert calculate(data)["ingredient_total_fen"] == 125


def test_fee_lines_round_half_up_individually_and_zero_fees_remain_visible():
    data = worksheet(sale_price_fen=1)
    data["channels"][0]["fees"] = [fee("half-a", rate_bps=5000), fee("half-b", rate_bps=5000), fee("zero", rate_bps=0)]
    actual = channel(calculate(data))
    assert [row["amount_fen"] for row in actual["fee_lines"]] == [1, 1, 0]
    assert actual["fee_total_fen"] == 2


def test_loss_is_explicit_but_can_be_confirmed_as_a_reviewed_promotion():
    data = worksheet(sale_price_fen=100, monthly_volume=10, ingredients=[ingredient(purchase_price_fen=200)],
        overheads=[{"id": "rent", "name": "固定费用", "monthly_cost_fen": 10}])
    data["channels"][0]["fees"] = [fee(rate_bps=0, fixed_fen=100)]
    result = calculate(data)
    actual = channel(result)
    assert actual["product_gross_profit_fen"] == -100
    assert actual["contribution_profit_fen"] == -200 and actual["contribution_margin_bps"] == -20000
    assert actual["estimated_profit_fen"] == -201 and actual["monthly_estimated_profit_fen"] == -2010
    assert actual["break_even_volume"] is None
    assert actual["break_even_price_fen"] == 301
    assert any(item["code"] == "CONTRIBUTION_LOSS" for item in result["warnings"])
    assert not any(item["blocking"] for item in result["warnings"])


def test_zero_receipts_have_no_margin_and_overhead_unknown_cannot_claim_full_price():
    data = worksheet(sale_price_fen=0, monthly_volume=None)
    result = calculate(data)
    assert result["allocated_overhead_fen"] == 0
    assert channel(result)["product_gross_margin_bps"] is None
    assert channel(result)["monthly_estimated_profit_fen"] is None
    assert channel(result)["break_even_price_fen"] == 100
    assert channel(result)["target_price_fen"] == 143
    data["overheads"] = [{"id": "rent", "name": "月租", "monthly_cost_fen": 10000}]
    result = calculate(data)
    assert result["allocated_overhead_fen"] is None
    for actual in result["channels"]:
        assert actual["estimated_profit_fen"] is None and actual["estimated_margin_bps"] is None
        assert actual["break_even_price_fen"] is None and actual["target_price_fen"] is None
    assert any(item["code"] == "OVERHEAD_ALLOCATION_REQUIRED" and item["blocking"] for item in result["warnings"])
    assert len([item for item in result["warnings"] if item["code"].endswith("PRICE_UNAVAILABLE")]) == 6


def test_100_percent_fees_have_no_price_without_subsidy_but_can_have_finite_solution():
    data = worksheet()
    data["channels"][0]["fees"] = [fee(rate_bps=10000)]
    result = calculate(data)
    assert channel(result)["break_even_price_fen"] is None and channel(result)["target_price_fen"] is None
    assert any(item["code"] == "BREAK_EVEN_PRICE_UNAVAILABLE" and item.get("platform") == PLATFORMS[0] for item in result["warnings"])
    data["platform_subsidy_fen"] = 200
    actual = channel(calculate(data))
    assert actual["break_even_price_fen"] == 0 and actual["target_price_fen"] == 0


def test_zero_net_slope_rounding_can_fail_at_one_fen_then_succeed_next_fen():
    data = worksheet(sale_price_fen=1, merchant_discount_fen=1, platform_subsidy_fen=1,
                     target_margin_bps=0, ingredients=[ingredient(purchase_price_fen=0)])
    data["channels"][0]["fees"] = [fee("a", rate_bps=5000), fee("b", rate_bps=5000)]
    actual = channel(calculate(data))
    assert actual["contribution_profit_fen"] == -1
    assert actual["break_even_price_fen"] == 2 and actual["target_price_fen"] == 2


def test_full_margin_requires_no_costs_and_positive_receipts():
    data = worksheet(target_margin_bps=10000)
    assert channel(calculate(data))["target_price_fen"] is None
    data["ingredients"][0]["purchase_price_fen"] = 0
    assert channel(calculate(data))["target_price_fen"] == 1


def test_fractional_overhead_is_display_rounded_but_price_and_monthly_profit_remain_exact():
    data = worksheet(sale_price_fen=0, monthly_volume=3, target_margin_bps=9000,
        ingredients=[ingredient(purchase_price_fen=0)],
        overheads=[{"id": "tiny-overhead", "name": "月费用", "monthly_cost_fen": 1}])
    result = calculate(data)
    assert result["allocated_overhead_fen"] == 0
    actual = channel(result)
    assert actual["estimated_profit_fen"] == 0 and actual["monthly_estimated_profit_fen"] == -1
    assert actual["break_even_price_fen"] == 1 and actual["target_price_fen"] == 4
    assert 3 * 3 - 1 < Decimal("0.9") * (3 * 3)
    assert 4 * 3 - 1 >= Decimal("0.9") * (4 * 3)
    assert any(item["code"] == "OVERHEAD_ROUNDING" and not item["blocking"] for item in result["warnings"])
    data["overheads"][0]["monthly_cost_fen"] = 2
    result = calculate(data)
    assert result["allocated_overhead_fen"] == 1
    assert channel(result)["estimated_profit_fen"] == -1
    assert channel(result)["break_even_price_fen"] == 1 and channel(result)["target_price_fen"] == 7


def test_reviews_are_scoped_to_selected_channel_and_example_is_always_blocking():
    data = worksheet(costs_reviewed=False, data_source="example")
    for item in data["channels"]:
        item["rates_reviewed"] = False
    result = calculate(data)
    rates = [item for item in result["warnings"] if item["code"] == "RATES_NOT_REVIEWED"]
    assert {item["platform"]: item["blocking"] for item in rates} == {PLATFORMS[0]: True, PLATFORMS[1]: False, PLATFORMS[2]: False}
    assert all(item["blocking"] for item in result["warnings"] if item["code"] in {"EXAMPLE_DATA", "COSTS_NOT_REVIEWED"})


@pytest.mark.parametrize("changes", [
    {"sale_price_fen": -1}, {"sale_price_fen": 1.0}, {"sale_price_fen": True}, {"sale_price_fen": "100"},
    {"merchant_discount_fen": 1001}, {"platform_subsidy_fen": MAX_MONEY_FEN + 1},
    {"target_margin_bps": 10001}, {"monthly_volume": 0}, {"monthly_volume": False}, {"costs_reviewed": "true"},
    {"selected_platform": "UNKNOWN"}, {"name": " "}, {"note": "x" * 2001}, {"unknown": "field"},
])
def test_strict_input_bounds(changes):
    with pytest.raises(ValidationError):
        WorksheetInput.model_validate(worksheet(**changes))


@pytest.mark.parametrize("changes", [
    {"usage_unit": "ml"}, {"purchase_unit": "KG"}, {"yield_bps": 0}, {"yield_bps": 10001},
    {"purchase_quantity": "0"}, {"purchase_quantity": "NaN"}, {"usage_quantity": "Infinity"},
    {"usage_quantity": "-1"}, {"usage_quantity": "0.0000001"}, {"usage_quantity": 1},
    {"purchase_quantity": "1e-9999999"}, {"usage_quantity": "1.000000000000000000000000000001"},
    {"purchase_quantity": "1000000001"}, {"purchase_quantity": "0.000001", "usage_quantity": "1000000000"},
])
def test_ingredient_validation(changes):
    with pytest.raises(ValidationError):
        WorksheetInput.model_validate(worksheet(ingredients=[ingredient(**changes)]))


def test_platforms_and_all_line_ids_are_unique_and_row_limits_are_enforced():
    data = worksheet()
    data["channels"][1]["platform"] = PLATFORMS[0]
    with pytest.raises(ValidationError):
        calculate(data)
    data = worksheet()
    data["variable_costs"] = [{"id": "rice", "name": "重复ID", "category": "other", "amount_fen": 0}]
    with pytest.raises(ValidationError):
        calculate(data)
    data = worksheet()
    data["channels"][0]["fees"] = [fee(str(index)) for index in range(13)]
    with pytest.raises(ValidationError):
        calculate(data)
    data = worksheet(ingredients=[ingredient(str(index)) for index in range(101)])
    with pytest.raises(ValidationError):
        calculate(data)


@pytest.mark.parametrize("changes", [{"rate_bps": -1}, {"rate_bps": 10001}, {"rate_bps": True},
                                      {"fixed_fen": -1}, {"fixed_fen": 0.5}, {"basis": "settlement"}])
def test_fee_rates_fixed_costs_and_bases_are_strictly_validated(changes):
    data = worksheet()
    data["channels"][0]["fees"] = [fee(**changes)]
    with pytest.raises(ValidationError):
        calculate(data)


def test_js_unsafe_monthly_totals_are_rejected_without_silent_precision_loss():
    data = worksheet(sale_price_fen=MAX_MONEY_FEN, monthly_volume=1000000)
    with pytest.raises(ValidationError, match="月度收益"):
        calculate(data)
    assert MAX_MONEY_FEN < MAX_SAFE_INTEGER


def test_js_safe_margin_boundary_and_minimum_yield_remain_exact():
    data = worksheet(sale_price_fen=1, monthly_volume=None,
                     ingredients=[ingredient(purchase_price_fen=900719925475)])
    assert channel(calculate(data))["product_gross_margin_bps"] == -9007199254740000
    data["ingredients"][0]["purchase_price_fen"] += 1
    with pytest.raises(ValidationError, match="利润率"):
        calculate(data)
    data = worksheet(ingredients=[ingredient(purchase_price_fen=1, yield_bps=1)])
    assert calculate(data)["ingredient_total_fen"] == 10000


@pytest.mark.parametrize("target,rates,discount,subsidy", [
    (0, [1300, 2700], 3, 1), (3000, [1000, 500, 200], 7, 3),
    (7000, [2000, 1000], 5, 30), (0, [8000, 4000], 3, 40),
    (5000, [2500, 2500], 1, 2), (0, [5000, 5000], 1, 1),
])
def test_price_solutions_match_independent_exhaustive_decimal_search(target, rates, discount, subsidy):
    data = worksheet(sale_price_fen=1000, merchant_discount_fen=discount, platform_subsidy_fen=subsidy,
                     target_margin_bps=target, ingredients=[ingredient(purchase_price_fen=17)])
    rows = [fee(str(index), rate_bps=rate, fixed_fen=index % 2,
                basis=("sale_price", "customer_paid", "merchant_receivable")[index % 3]) for index, rate in enumerate(rates)]
    data["channels"][0]["fees"] = rows
    actual = channel(calculate(data))
    for field, goal in (("break_even_price_fen", 0), ("target_price_fen", target)):
        expected = None
        for price in range(discount, 10001):
            receipts = price - discount + subsidy
            if goal and receipts == 0:
                continue
            profit = receipts - manual_fee(price, data, rows) - 17
            if profit * 10000 >= goal * receipts:
                expected = price
                break
        assert actual[field] == expected


def test_regular_and_near_total_fee_preview_are_fast_and_still_find_exact_price():
    started = monotonic()
    for _ in range(10):
        calculate(worksheet())
    assert monotonic() - started < 1
    data = worksheet(target_margin_bps=1)
    for index, item in enumerate(data["channels"]):
        item["fees"] = [fee(f"{index}-{number}", rate_bps=833 if number < 11 else 835 - index % 2,
                            basis=("sale_price", "customer_paid", "merchant_receivable")[number % 3]) for number in range(12)]
    started = monotonic()
    result = calculate(data)
    elapsed = monotonic() - started
    assert elapsed < 1, f"extreme preview took {elapsed:.3f}s"
    for index, actual in enumerate(result["channels"]):
        for field, goal in (("break_even_price_fen", 0), ("target_price_fen", 1)):
            price = actual[field]
            assert price is not None
            profit = price - manual_fee(price, data, data["channels"][index]["fees"]) - 100
            assert profit * 10000 >= goal * price


def test_result_shape_is_fixed_and_calculation_does_not_mutate_inputs():
    data = worksheet()
    original = deepcopy(data)
    result = calculate(data)
    assert data == original
    assert set(result) == {"rule_version", "customer_paid_fen", "merchant_receivable_fen", "ingredient_total_fen",
        "variable_total_fen", "direct_cost_fen", "monthly_overhead_fen", "allocated_overhead_fen",
        "ingredient_lines", "channels", "warnings"}
    assert set(channel(result)) == {"platform", "fee_lines", "fee_total_fen", "settlement_fen",
        "product_gross_profit_fen", "product_gross_margin_bps", "contribution_profit_fen", "contribution_margin_bps",
        "estimated_profit_fen", "estimated_margin_bps", "monthly_estimated_profit_fen", "break_even_price_fen",
        "target_price_fen", "break_even_volume"}
