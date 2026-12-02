from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Platform = Literal["DOUYIN_LIFE", "MEITUAN_CATERING", "TAOBAO_SHANGOU_INSTORE"]
Industry = Literal["CATERING", "BEAUTY", "LEISURE", "FITNESS", "RETAIL", "HOTEL",
                   "EDUCATION", "HOME_SERVICE", "AUTO_SERVICE", "HEALTH", "OTHER"]
MAX_IMPORT_ROWS = 100
MAX_VALUE = 1_000_000_000_000
Value = Annotated[int, Field(strict=True, ge=0, le=MAX_VALUE)]

FIELDS = (
    "paid_gmv_fen", "paid_order_count", "refund_amount_fen", "refund_order_count",
    "paid_cohort_refund_order_count", "verification_amount_fen", "verification_count",
    "ad_spend_fen", "ad_attributed_gmv_fen", "platform_fee_fen", "fulfillment_cost_fen",
    "other_cost_fen", "exposure_count", "visit_count", "new_customer_count", "returning_customer_count",
)
INDUSTRIES = ("CATERING", "BEAUTY", "LEISURE", "FITNESS", "RETAIL", "HOTEL", "EDUCATION",
              "HOME_SERVICE", "AUTO_SERVICE", "HEALTH", "OTHER")


class DailyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    business_date: date
    outlet: Annotated[str, Field(min_length=1, max_length=60)]
    industry: Industry
    platform: Platform
    paid_gmv_fen: Value | None = None
    paid_order_count: Value | None = None
    refund_amount_fen: Value | None = None
    refund_order_count: Value | None = None
    paid_cohort_refund_order_count: Value | None = None
    verification_amount_fen: Value | None = None
    verification_count: Value | None = None
    ad_spend_fen: Value | None = None
    ad_attributed_gmv_fen: Value | None = None
    platform_fee_fen: Value | None = None
    fulfillment_cost_fen: Value | None = None
    other_cost_fen: Value | None = None
    exposure_count: Value | None = None
    visit_count: Value | None = None
    new_customer_count: Value | None = None
    returning_customer_count: Value | None = None

    @field_validator("business_date", mode="before")
    @classmethod
    def canonical_date(cls, value):
        if type(value) is str:
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                raise ValueError("经营日期须为有效的 YYYY-MM-DD 日期") from None
            if parsed.isoformat() != value:
                raise ValueError("经营日期须为 YYYY-MM-DD")
            return parsed
        if type(value) is not date:
            raise ValueError("经营日期须为 YYYY-MM-DD")
        return value

    @field_validator("outlet")
    @classmethod
    def clean_outlet(cls, value):
        if any(ord(character) < 32 for character in value):
            raise ValueError("门店名称不能含控制字符")
        if value == "ALL":
            raise ValueError("门店名称不能为保留值 ALL")
        return value

    @model_validator(mode="after")
    def consistent_cohort(self):
        if self.paid_cohort_refund_order_count is not None:
            if self.paid_order_count is None:
                raise ValueError("填写支付归属退款订单数时，也须填写同日支付订单数")
            if self.paid_cohort_refund_order_count > self.paid_order_count:
                raise ValueError("支付归属退款订单数不能超过同批支付订单数")
        if all(getattr(self, field) is None for field in FIELDS):
            raise ValueError("每行至少填写一项经营指标；留空代表未采集，0 代表已核对为零")
        if (self.paid_order_count == 0 and self.paid_gmv_fen not in (None, 0)):
            raise ValueError("支付订单为 0 时支付金额不能大于 0")
        return self


class ImportInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rows: Annotated[list[DailyInput], Field(min_length=1, max_length=MAX_IMPORT_ROWS)]

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [(row.outlet, row.platform, row.business_date) for row in self.rows]
        if len(keys) != len(set(keys)):
            raise ValueError("同批报表内门店、平台、日期不能重复")
        outlet_industries = {}
        for row in self.rows:
            if row.outlet in outlet_industries and outlet_industries[row.outlet] != row.industry:
                raise ValueError("同批报表内同一门店须使用同一行业")
            outlet_industries[row.outlet] = row.industry
        return self


class ConfirmImport(ImportInput):
    expected_hash: Annotated[str, Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]
