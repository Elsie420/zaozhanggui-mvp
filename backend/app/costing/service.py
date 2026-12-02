"""Deterministic worksheet persistence, merchant review and exact-version exports."""
import csv
from io import StringIO
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ..models import Store
from ..services.common import audit, content_hash, fail, now, scope_values, scoped
from .calculation import calculate
from .models import CostWorksheet, CostWorksheetConfirmation, CostWorksheetVersion
from .schemas import WorksheetInput

SCHEMA_VERSION = "1"
MAX_WORKSHEETS = 100
_UNSET = object()


def preview_calculation(data: WorksheetInput):
    try:
        return calculate(data)
    except ValueError:
        fail("COSTING_CALCULATION_INVALID", "金额或测算结果超出支持范围，请核对成本、收入和销量", 422)


def _lock_store(session, actor):
    # An aggregate lock also serializes creation before the client UUID exists.
    store = session.scalar(select(Store).where(Store.tenant_id == actor.tenant_id,
                           Store.id == actor.store_id).with_for_update())
    if store is None:
        fail("COSTING_STORE_NOT_FOUND", "没有可访问的门店", 404)


def worksheet_for(session, actor, worksheet_id: UUID, *, lock=False):
    query = scoped(CostWorksheet, actor).where(CostWorksheet.id == worksheet_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        fail("COSTING_NOT_FOUND", "没有该成本核算表", 404)
    return row


def _version_for(session, actor, row, version=None):
    item = session.scalar(scoped(CostWorksheetVersion, actor).where(
        CostWorksheetVersion.worksheet_id == row.id,
        CostWorksheetVersion.version == (row.current_version if version is None else version)))
    if item is None:
        fail("COSTING_VERSION_NOT_FOUND", "没有该成本核算版本", 404)
    return item


def _confirmation_for(session, actor, row, version):
    return session.scalar(scoped(CostWorksheetConfirmation, actor).where(
        CostWorksheetConfirmation.worksheet_id == row.id,
        CostWorksheetConfirmation.version == version))


def worksheet_json(session, actor, row, version=None, *, snapshot=None, confirmation=_UNSET):
    item = snapshot if snapshot is not None else _version_for(session, actor, row, version)
    if confirmation is _UNSET:
        confirmation = _confirmation_for(session, actor, row, item.version)
    is_current = item.version == row.current_version
    confirmed = confirmation is not None and (not is_current or row.current_confirmation_id == confirmation.id)
    updated_at = row.updated_at if is_current else (confirmation.created_at if confirmed else item.created_at)
    return {"id": str(row.id), "version": item.version, "status": "confirmed" if confirmed else "draft",
            "content_hash": item.content_hash, "data": item.data, "calculation": item.calculation,
            "created_at": row.created_at.isoformat(), "updated_at": updated_at.isoformat(),
            "confirmed_at": confirmation.created_at.isoformat() if confirmed else None}


def list_worksheets(session, actor):
    rows = list(session.scalars(scoped(CostWorksheet, actor).order_by(
        CostWorksheet.updated_at.desc(), CostWorksheet.id.desc()).limit(MAX_WORKSHEETS)))
    if not rows:
        return []
    ids = [row.id for row in rows]
    versions = {(item.worksheet_id, item.version): item for item in session.scalars(
        scoped(CostWorksheetVersion, actor).join(CostWorksheet,
            (CostWorksheet.id == CostWorksheetVersion.worksheet_id)
            & (CostWorksheet.tenant_id == CostWorksheetVersion.tenant_id)
            & (CostWorksheet.store_id == CostWorksheetVersion.store_id)
            & (CostWorksheet.current_version == CostWorksheetVersion.version))
        .where(CostWorksheetVersion.worksheet_id.in_(ids)))}
    confirmations = {item.worksheet_id: item for item in session.scalars(
        scoped(CostWorksheetConfirmation, actor).join(CostWorksheet,
            (CostWorksheet.current_confirmation_id == CostWorksheetConfirmation.id)
            & (CostWorksheet.tenant_id == CostWorksheetConfirmation.tenant_id)
            & (CostWorksheet.store_id == CostWorksheetConfirmation.store_id))
        .where(CostWorksheetConfirmation.worksheet_id.in_(ids)))}
    return [worksheet_json(session, actor, row, snapshot=versions[(row.id, row.current_version)],
                           confirmation=confirmations.get(row.id)) for row in rows]


def list_versions(session, actor, worksheet_id):
    row = worksheet_for(session, actor, worksheet_id)
    versions = list(session.scalars(scoped(CostWorksheetVersion, actor).where(
        CostWorksheetVersion.worksheet_id == row.id).order_by(CostWorksheetVersion.version.desc())))
    confirmations = {item.version: item for item in session.scalars(
        scoped(CostWorksheetConfirmation, actor).where(CostWorksheetConfirmation.worksheet_id == row.id))}
    return [worksheet_json(session, actor, row, snapshot=item, confirmation=confirmations.get(item.version))
            for item in versions]


def save_worksheet(session, actor, worksheet_id, expected_version, data: WorksheetInput):
    _lock_store(session, actor)
    row = session.scalar(scoped(CostWorksheet, actor).where(CostWorksheet.id == worksheet_id).with_for_update())
    values = data.model_dump(mode="json")
    if row is not None:
        current = _version_for(session, actor, row)
        if current.data == values:
            return worksheet_json(session, actor, row, snapshot=current)
        if expected_version != row.current_version:
            fail("COSTING_VERSION_CONFLICT", "核算表已被更新，请重新载入最新版本", 409)
    elif expected_version != 0:
        fail("COSTING_NOT_FOUND", "没有该成本核算表，请重新载入", 404)
    elif session.scalar(select(func.count()).select_from(CostWorksheet).where(
            CostWorksheet.tenant_id == actor.tenant_id, CostWorksheet.store_id == actor.store_id)) >= MAX_WORKSHEETS:
        fail("COSTING_LIMIT_REACHED", "每个门店最多保存100张成本核算表", 409)

    result = preview_calculation(data)
    fingerprint = content_hash({"schema_version": SCHEMA_VERSION, "data": values, "calculation": result})
    changed_at = now()
    if row is None:
        # Another store may coincidentally submit the same UUID. A conflict must
        # remain a domain response, including when both inserts arrive together.
        inserted = session.scalar(insert(CostWorksheet).values(
            id=worksheet_id, **scope_values(actor), current_version=1, current_content_hash=fingerprint,
            created_at=changed_at, updated_at=changed_at).on_conflict_do_nothing(
                index_elements=[CostWorksheet.id]).returning(CostWorksheet.id))
        if inserted is None:
            fail("COSTING_ID_CONFLICT", "该核算表编号已使用，请新建核算表后重试", 409)
        row = session.scalar(scoped(CostWorksheet, actor).where(CostWorksheet.id == worksheet_id))
        version = 1
    else:
        version = row.current_version + 1
        row.current_version = version
        row.current_content_hash = fingerprint
        row.current_confirmation_id = None
        row.updated_at = changed_at
    item = CostWorksheetVersion(**scope_values(actor), worksheet_id=row.id, version=version,
        schema_version=SCHEMA_VERSION, rule_version=result["rule_version"], content_hash=fingerprint,
        data=values, calculation=result, created_by=actor.user_id, created_at=changed_at)
    session.add(item)
    session.flush()
    audit(session, actor, "COSTING_SAVED", "cost_worksheet", row.id,
          details={"version": version, "content_hash": fingerprint})
    return worksheet_json(session, actor, row, snapshot=item)


def confirm_worksheet(session, actor, worksheet_id, expected_version, expected_hash):
    _lock_store(session, actor)
    row = worksheet_for(session, actor, worksheet_id, lock=True)
    if row.current_version != expected_version or row.current_content_hash != expected_hash:
        fail("COSTING_VERSION_CONFLICT", "核算内容已变化，请检查最新版本后确认", 409)
    item = _version_for(session, actor, row)
    data, calculation = item.data, item.calculation
    if data["data_source"] != "merchant":
        fail("COSTING_EXAMPLE_NOT_CONFIRMABLE", "示例成本不能确认为本店成本，请先填写商家数据", 409)
    if not data["costs_reviewed"]:
        fail("COSTING_COSTS_NOT_REVIEWED", "请先核对食材、变动成本和固定成本", 409)
    channel = next((entry for entry in data["channels"] if entry["platform"] == data["selected_platform"]), None)
    if channel is None or not channel["rates_reviewed"]:
        fail("COSTING_RATES_NOT_REVIEWED", "请先核对当前渠道的费用项目和费率", 409)
    blocking = [warning for warning in calculation["warnings"] if warning["blocking"]
                and warning.get("platform") in (None, data["selected_platform"])]
    if blocking:
        fail("COSTING_CONFIRM_BLOCKED", blocking[0]["message"], 409)
    if row.current_confirmation_id is not None:
        return worksheet_json(session, actor, row, snapshot=item)
    confirmation = CostWorksheetConfirmation(id=uuid4(), **scope_values(actor), worksheet_id=row.id,
        version=row.current_version, content_hash=row.current_content_hash, confirmed_by=actor.user_id,
        created_at=now())
    session.add(confirmation)
    session.flush()
    row.current_confirmation_id = confirmation.id
    row.updated_at = confirmation.created_at
    session.flush()
    audit(session, actor, "COSTING_CONFIRMED", "cost_worksheet", row.id,
          details={"version": item.version, "content_hash": item.content_hash})
    return worksheet_json(session, actor, row, snapshot=item, confirmation=confirmation)


FIELD_LABELS = {
    "id": "行编号", "name": "名称", "note": "备注", "data_source": "成本来源",
    "selected_platform": "选中渠道", "sale_price_fen": "套餐售价（分）",
    "merchant_discount_fen": "商家承担优惠（分）", "platform_subsidy_fen": "平台补贴实收（分）",
    "target_margin_bps": "目标利润率（万分比）", "monthly_volume": "预计月核销份数", "costs_reviewed": "成本已核对",
    "dish": "所属菜品", "purchase_price_fen": "采购价格（分）", "purchase_quantity": "采购数量",
    "purchase_unit": "采购单位", "usage_quantity": "净使用数量", "usage_unit": "使用单位",
    "yield_bps": "出成率（万分比）", "category": "费用类别", "amount_fen": "金额（分）",
    "monthly_cost_fen": "每月固定成本（分）", "platform": "渠道", "rates_reviewed": "渠道费用已核对",
    "kind": "费用类别", "rate_bps": "费率（万分比）", "fixed_fen": "每份固定费用（分）", "basis": "计费基数",
    "rule_version": "计算规则版本", "customer_paid_fen": "顾客实付（分）", "merchant_receivable_fen": "商家应收（分）",
    "ingredient_total_fen": "食材成本（分）", "variable_total_fen": "其他变动成本（分）", "direct_cost_fen": "直接成本（分）",
    "monthly_overhead_fen": "每月固定成本总额（分）", "allocated_overhead_fen": "每份固定成本分摊（分）",
    "cost_fen": "食材成本（分）", "basis_fen": "计费基数金额（分）", "fee_total_fen": "渠道费用总额（分）",
    "settlement_fen": "扣费后结算估算（分）", "product_gross_profit_fen": "产品毛利（分）",
    "product_gross_margin_bps": "产品毛利率（万分比）", "contribution_profit_fen": "扣渠道费用后贡献（分）",
    "contribution_margin_bps": "贡献利润率（万分比）", "estimated_profit_fen": "分摊后经营收益估算（分）",
    "estimated_margin_bps": "分摊后收益率（万分比）", "monthly_estimated_profit_fen": "月经营收益估算（分）",
    "break_even_price_fen": "成本平衡参考价（分）", "target_price_fen": "目标收益参考价（分）",
    "break_even_volume": "月固定成本平衡份数", "code": "提示编号", "message": "提示内容", "blocking": "阻止确认",
}

VALUE_LABELS = {
    "merchant": "商家填写", "example": "示例数据", "DOUYIN_LIFE": "抖音生活服务", "MEITUAN_CATERING": "美团餐饮到店",
    "TAOBAO_SHANGOU_INSTORE": "淘宝闪购到店", "packaging": "包装", "seasoning": "调料", "labor": "人工",
    "energy": "能源", "other": "其他", "platform": "平台", "influencer": "达人", "payment": "支付", "tax": "税费",
    "sale_price": "套餐售价", "customer_paid": "顾客实付", "merchant_receivable": "商家应收",
    "g": "克", "kg": "千克", "ml": "毫升", "l": "升", "piece": "个", "portion": "份", "bag": "袋", "bottle": "瓶",
}


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, str) and (value[:1] in ("\t", "\r", "\n") or value.lstrip()[:1] in ("=", "+", "-", "@")):
        return "'" + value
    return value


def export_worksheet(session, actor, worksheet_id, version):
    row = worksheet_for(session, actor, worksheet_id)
    item = _version_for(session, actor, row, version)
    snapshot = worksheet_json(session, actor, row, snapshot=item)
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")

    def write(section, label, field, value):
        writer.writerow([_csv_cell(cell) for cell in (section, label, field, value)])

    def fields(section, label, values, *, exclude=()):
        for key, value in values.items():
            if key in exclude:
                continue
            if key in ("data_source", "selected_platform", "platform", "category", "kind", "basis", "purchase_unit", "usage_unit"):
                value = VALUE_LABELS.get(value, value)
            write(section, label, FIELD_LABELS.get(key, key), value)

    write("区块", "项目", "字段", "值")
    for field, value in (("核算表编号", str(row.id)), ("保存版本", item.version), ("内容校验值", item.content_hash),
                         ("数据结构版本", item.schema_version), ("版本保存时间", item.created_at.isoformat()),
                         ("确认状态", "商家已核对" if snapshot["status"] == "confirmed" else "草稿未确认"),
                         ("商家确认时间", snapshot["confirmed_at"]),
                         ("测算口径", "商家手工假设的经营收益估算，未经平台结算核对，不是会计净利润")):
        write("导出信息", "", field, value)
    data, calculation = item.data, item.calculation
    fields("套餐信息", data["name"], data, exclude=("ingredients", "variable_costs", "overheads", "channels"))
    for index, ingredient in enumerate(data["ingredients"], 1):
        fields("食材明细", f"{index}. {ingredient['name']}", ingredient)
    for index, cost in enumerate(data["variable_costs"], 1):
        fields("每份变动成本", f"{index}. {cost['name']}", cost)
    for index, overhead in enumerate(data["overheads"], 1):
        fields("每月固定成本", f"{index}. {overhead['name']}", overhead)
    for channel in data["channels"]:
        label = VALUE_LABELS.get(channel["platform"], channel["platform"])
        fields("渠道假设", label, channel, exclude=("fees",))
        for index, fee in enumerate(channel["fees"], 1):
            fields("渠道费用明细", f"{label} / {index}. {fee['name']}", fee)
    fields("成本与收入计算", "", calculation, exclude=("ingredient_lines", "channels", "warnings"))
    ingredient_names = {entry["id"]: entry["name"] for entry in data["ingredients"]}
    for ingredient in calculation["ingredient_lines"]:
        fields("食材成本计算", ingredient_names.get(ingredient["id"], ingredient["id"]), ingredient)
    fee_names = {(channel["platform"], fee["id"]): fee["name"] for channel in data["channels"] for fee in channel["fees"]}
    for channel in calculation["channels"]:
        label = VALUE_LABELS.get(channel["platform"], channel["platform"])
        fields("渠道收益计算", label, channel, exclude=("fee_lines",))
        for fee in channel["fee_lines"]:
            fields("渠道费用计算", label + " / " + fee_names.get((channel["platform"], fee["id"]), fee["id"]), fee)
    for index, warning in enumerate(calculation["warnings"], 1):
        fields("核算提示", str(index), warning)
    return {"filename": f"costing-{row.id}-v{item.version}.csv", "content": "\ufeff" + stream.getvalue()}
