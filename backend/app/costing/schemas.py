from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..platforms.registry import PLATFORMS

MAX_SAFE_INTEGER = 9_007_199_254_740_991
MAX_MONEY_FEN = 1_000_000_000_000
MAX_MONTHLY_VOLUME = 1_000_000

Platform = Literal["DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"]
Unit = Literal["g", "kg", "ml", "l", "piece", "portion", "bag", "bottle"]
FeeBasis = Literal["sale_price", "customer_paid", "merchant_receivable"]
Money = Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY_FEN)]
Bps = Annotated[int, Field(strict=True, ge=0, le=10000)]
SafeInteger = Annotated[int, Field(strict=True, ge=-MAX_SAFE_INTEGER, le=MAX_SAFE_INTEGER)]
LineID = Annotated[str, Field(min_length=1, max_length=64)]
Name = Annotated[str, Field(min_length=1, max_length=100)]

UNIT_GROUP = {"g": "mass", "kg": "mass", "ml": "volume", "l": "volume",
              "piece": "piece", "portion": "portion", "bag": "bag", "bottle": "bottle"}
UNIT_FACTOR = {"g": 1, "kg": 1000, "ml": 1, "l": 1000,
               "piece": 1, "portion": 1, "bag": 1, "bottle": 1}


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class IngredientInput(Schema):
    id: LineID
    dish: Annotated[str, Field(max_length=100)]
    name: Name
    purchase_price_fen: Money
    purchase_quantity: Annotated[str, Field(min_length=1, max_length=32)]
    purchase_unit: Unit
    usage_quantity: Annotated[str, Field(min_length=1, max_length=32)]
    usage_unit: Unit
    yield_bps: Annotated[int, Field(strict=True, ge=1, le=10000)]

    @field_validator("purchase_quantity", "usage_quantity")
    @classmethod
    def positive_decimal(cls, value):
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise ValueError("数量必须是有效的十进制字符串") from None
        if not number.is_finite() or number <= 0 or number > Decimal("1000000000"):
            raise ValueError("数量须大于 0 且不超过 1000000000")
        parts = number.as_tuple()
        exponent = parts.exponent
        for digit in reversed(parts.digits):
            if digit:
                break
            exponent += 1
        if exponent < -6:
            raise ValueError("数量最多支持六位小数")
        with localcontext() as context:
            context.prec = 64
            return format(number.normalize(), "f")

    @property
    def cost_fen(self):
        with localcontext() as context:
            context.prec = 64
            numerator = (Decimal(self.purchase_price_fen) * Decimal(self.usage_quantity)
                         * UNIT_FACTOR[self.usage_unit] * 10000)
            denominator = Decimal(self.purchase_quantity) * UNIT_FACTOR[self.purchase_unit] * self.yield_bps
            return int((numerator / denominator).quantize(Decimal(1), rounding=ROUND_HALF_UP))

    @model_validator(mode="after")
    def compatible_units_and_size(self):
        if UNIT_GROUP[self.purchase_unit] != UNIT_GROUP[self.usage_unit]:
            raise ValueError("采购单位与用量单位不兼容；仅支持 g/kg、ml/l 或相同计数单位")
        if self.cost_fen > MAX_MONEY_FEN:
            raise ValueError("单项食材成本过大，请核对采购数量、净用量和出成率")
        return self


class VariableCostInput(Schema):
    id: LineID
    name: Name
    category: Literal["packaging", "seasoning", "labor", "energy", "other"]
    amount_fen: Money


class OverheadInput(Schema):
    id: LineID
    name: Name
    monthly_cost_fen: Money


class FeeInput(Schema):
    id: LineID
    name: Name
    kind: Literal["platform", "influencer", "payment", "tax", "other"]
    rate_bps: Bps
    fixed_fen: Money
    basis: FeeBasis


class ChannelInput(Schema):
    platform: Platform
    rates_reviewed: bool
    fees: Annotated[list[FeeInput], Field(max_length=12)]


class WorksheetInput(Schema):
    name: Name
    note: Annotated[str, Field(max_length=2000)]
    data_source: Literal["merchant", "example"]
    selected_platform: Platform
    sale_price_fen: Money
    merchant_discount_fen: Money
    platform_subsidy_fen: Money
    target_margin_bps: Bps
    monthly_volume: Annotated[int, Field(strict=True, ge=1, le=MAX_MONTHLY_VOLUME)] | None
    costs_reviewed: bool
    ingredients: Annotated[list[IngredientInput], Field(max_length=100)]
    variable_costs: Annotated[list[VariableCostInput], Field(max_length=30)]
    overheads: Annotated[list[OverheadInput], Field(max_length=30)]
    channels: Annotated[list[ChannelInput], Field(min_length=3, max_length=3)]

    @model_validator(mode="after")
    def coherent_worksheet(self):
        if self.merchant_discount_fen > self.sale_price_fen:
            raise ValueError("商家优惠不能超过售价")
        if {channel.platform for channel in self.channels} != set(PLATFORMS):
            raise ValueError("三个支持的平台必须各有且只有一条渠道设置")
        rows = [*self.ingredients, *self.variable_costs, *self.overheads,
                *(fee for channel in self.channels for fee in channel.fees)]
        identifiers = [row.id for row in rows]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("所有明细行 ID 必须唯一")
        # Guard JSON consumers from integer precision loss, including very large losses.
        direct = sum(row.cost_fen for row in self.ingredients) + sum(row.amount_fen for row in self.variable_costs)
        overhead = sum(row.monthly_cost_fen for row in self.overheads)
        receipt = self.sale_price_fen - self.merchant_discount_fen + self.platform_subsidy_fen
        allocation = None
        if self.monthly_volume:
            allocation = (overhead * 2 + self.monthly_volume) // (2 * self.monthly_volume)
        elif overhead == 0:
            allocation = 0
        for channel in self.channels:
            bases = {"sale_price": self.sale_price_fen, "customer_paid": self.sale_price_fen - self.merchant_discount_fen,
                     "merchant_receivable": receipt}
            fee = sum((bases[row.basis] * row.rate_bps + 5000) // 10000 + row.fixed_fen for row in channel.fees)
            contribution = receipt - direct - fee
            profits = [receipt - direct, contribution]
            if allocation is not None:
                profits.append(contribution - allocation)
            if receipt and any(abs(profit) * 10000 > MAX_SAFE_INTEGER * receipt for profit in profits):
                raise ValueError("利润率超出安全计算范围，请核对成本与收入")
            if self.monthly_volume and abs(contribution * self.monthly_volume - overhead) > MAX_SAFE_INTEGER:
                raise ValueError("月度收益超出安全计算范围，请核对金额与销量")
        return self


class IngredientLine(Schema):
    id: str
    cost_fen: SafeInteger


class FeeLine(Schema):
    id: str
    basis_fen: SafeInteger
    amount_fen: SafeInteger


class ChannelCalculation(Schema):
    platform: Platform
    fee_lines: list[FeeLine]
    fee_total_fen: SafeInteger
    settlement_fen: SafeInteger
    product_gross_profit_fen: SafeInteger
    product_gross_margin_bps: SafeInteger | None
    contribution_profit_fen: SafeInteger
    contribution_margin_bps: SafeInteger | None
    estimated_profit_fen: SafeInteger | None
    estimated_margin_bps: SafeInteger | None
    monthly_estimated_profit_fen: SafeInteger | None
    break_even_price_fen: SafeInteger | None
    target_price_fen: SafeInteger | None
    break_even_volume: SafeInteger | None


class CalculationWarning(Schema):
    code: str
    message: str
    blocking: bool
    platform: Platform | None = None


class Calculation(Schema):
    rule_version: str
    customer_paid_fen: SafeInteger
    merchant_receivable_fen: SafeInteger
    ingredient_total_fen: SafeInteger
    variable_total_fen: SafeInteger
    direct_cost_fen: SafeInteger
    monthly_overhead_fen: SafeInteger
    allocated_overhead_fen: SafeInteger | None
    ingredient_lines: list[IngredientLine]
    channels: list[ChannelCalculation]
    warnings: list[CalculationWarning]
