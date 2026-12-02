import csv
from decimal import Decimal, InvalidOperation
from io import StringIO
import re

from pydantic import ValidationError

from ..services.common import fail
from .schemas import FIELDS, ImportInput, MAX_IMPORT_ROWS

HEADERS = {
    "business_date": "日期", "outlet": "门店", "industry": "行业", "platform": "平台",
    "paid_gmv_fen": "支付金额(元)", "paid_order_count": "支付订单数",
    "refund_amount_fen": "退款金额(元)", "refund_order_count": "退款订单数",
    "paid_cohort_refund_order_count": "支付归属退款订单数",
    "verification_amount_fen": "核销金额(元)", "verification_count": "核销次数",
    "ad_spend_fen": "投放费用(元)", "ad_attributed_gmv_fen": "投放归因支付金额(元)",
    "platform_fee_fen": "平台费用(元)", "fulfillment_cost_fen": "履约成本(元)",
    "other_cost_fen": "其他费用(元)", "exposure_count": "曝光次数", "visit_count": "访问次数",
    "new_customer_count": "新客人数", "returning_customer_count": "老客人数",
}
INDUSTRY_LABELS = {"CATERING": "餐饮茶饮", "BEAUTY": "丽人美业", "LEISURE": "休闲娱乐",
    "FITNESS": "运动健身", "RETAIL": "实体零售", "HOTEL": "酒店住宿", "EDUCATION": "教育培训",
    "HOME_SERVICE": "家政服务", "AUTO_SERVICE": "汽车服务", "HEALTH": "健康服务", "OTHER": "其他到店"}
PLATFORM_LABELS = {"DOUYIN_LIFE": "抖音生活服务", "MEITUAN_CATERING": "美团餐饮到店",
                   "TAOBAO_SHANGOU_INSTORE": "淘宝闪购到店"}
INDUSTRY_ALIASES = {value: key for key, value in INDUSTRY_LABELS.items()}
INDUSTRY_ALIASES.update({"餐饮": "CATERING", "美业": "BEAUTY", "零售": "RETAIL"})
PLATFORM_ALIASES = {value: key for key, value in PLATFORM_LABELS.items()}
PLATFORM_ALIASES.update({"抖音": "DOUYIN_LIFE", "美团": "MEITUAN_CATERING", "美团到店": "MEITUAN_CATERING",
                         "淘宝闪购": "TAOBAO_SHANGOU_INSTORE", "淘宝闪购到店业务": "TAOBAO_SHANGOU_INSTORE"})


def parse_csv(text):
    if len(text.encode("utf-8")) > 120_000:
        fail("ANALYTICS_CSV_TOO_LARGE", "报表过大，请每次导入不超过 100 行且小于 120 KB 的 CSV", 422)
    try:
        reader = csv.DictReader(StringIO(text.lstrip("\ufeff")), strict=True)
        if not reader.fieldnames:
            fail("ANALYTICS_CSV_HEADERS", "CSV 缺少表头，请先下载日报模板", 422)
        aliases = {value: key for key, value in HEADERS.items()}
        keys, yuan_columns = {}, set()
        for header in reader.fieldnames:
            cleaned = header.strip()
            # Exported example records are deliberately not importable into real mode.
            if cleaned == "数据性质":
                keys[header] = "_source_kind"
                continue
            key = cleaned if cleaned in HEADERS else aliases.get(cleaned)
            if key is None:
                fail("ANALYTICS_CSV_HEADERS", f"不支持的列：{cleaned}，请使用下载的日报模板", 422)
            if key in keys.values():
                fail("ANALYTICS_CSV_HEADERS", f"表头重复：{cleaned}", 422)
            keys[header] = key
            if key.endswith("_fen") and cleaned != key:
                yuan_columns.add(key)
        if any(key not in keys.values() for key in ("business_date", "outlet", "industry", "platform")):
            fail("ANALYTICS_CSV_HEADERS", "CSV 必须包含日期、门店、行业、平台四列", 422)
        rows = []
        for line_number, record in enumerate(reader, start=2):
            if None in record:
                fail("ANALYTICS_CSV_ROW", f"第 {line_number} 行列数超过表头，请核对逗号和引号", 422)
            if all(value is None or not value.strip() for value in record.values()):
                continue
            row = {keys[key]: value.strip() if value is not None else "" for key, value in record.items()}
            if row.pop("_source_kind", "") == "示例数据":
                fail("ANALYTICS_CSV_EXAMPLE", "示例数据导出仅供查看，不能作为真实报表导入", 422)
            row["industry"] = INDUSTRY_ALIASES.get(row["industry"], row["industry"])
            row["platform"] = PLATFORM_ALIASES.get(row["platform"], row["platform"])
            name = row["outlet"]
            if len(name) > 1 and name[0] == "'" and name[1] in "=+-@":
                row["outlet"] = name[1:]
            for key in FIELDS:
                value = row.get(key, "")
                if value == "":
                    row[key] = None
                    continue
                pattern = r"\d+(?:\.\d{1,2})?" if key in yuan_columns else r"\d+"
                if not re.fullmatch(pattern, value):
                    fail("ANALYTICS_CSV_NUMBER", f"第 {line_number} 行 {HEADERS[key]} 须为非负数，金额最多两位小数，次数须为整数", 422)
                try:
                    row[key] = int(Decimal(value) * 100) if key in yuan_columns else int(value)
                except (InvalidOperation, ValueError, OverflowError):
                    fail("ANALYTICS_CSV_NUMBER", f"第 {line_number} 行 {HEADERS[key]} 数值无效", 422)
            rows.append(row)
            if len(rows) > MAX_IMPORT_ROWS:
                fail("ANALYTICS_CSV_ROW_LIMIT", f"每次最多导入 {MAX_IMPORT_ROWS} 行，请按日期拆分报表", 422)
    except csv.Error:
        fail("ANALYTICS_CSV_INVALID", "CSV 引号或分隔符无效，请使用 UTF-8 逗号分隔报表", 422)
    try:
        validated = ImportInput.model_validate({"rows": rows})
    except ValidationError as error:
        first = error.errors()[0]
        location = first.get("loc", ())
        line = f"第 {location[1] + 2} 行：" if len(location) > 1 and type(location[1]) is int else ""
        fail("ANALYTICS_CSV_INVALID", line + first["msg"].removeprefix("Value error, "), 422)
    return {"rows": [row.model_dump(mode="json") for row in validated.rows]}


def _safe(value):
    text = str(value)
    return "'" + text if text[:1] in "=+-@" else text


def csv_content(rows, *, mode=None):
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    columns = list(HEADERS)
    writer.writerow([*(HEADERS[key] for key in columns), *(["数据性质"] if mode else [])])
    for row in rows:
        values = []
        for key in columns:
            value = row.get(key)
            if value is None:
                cell = ""
            elif key.endswith("_fen"):
                cell = f"{value // 100}.{value % 100:02d}"
            elif key == "industry":
                cell = INDUSTRY_LABELS.get(value, value)
            elif key == "platform":
                cell = PLATFORM_LABELS.get(value, value)
            else:
                cell = _safe(value)
            values.append(cell)
        if mode:
            values.append("示例数据" if mode == "MOCK" else "真实报表")
        writer.writerow(values)
    return "\ufeff" + stream.getvalue()
