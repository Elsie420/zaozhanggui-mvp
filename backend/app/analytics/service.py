import csv
from datetime import date, datetime, timedelta
from io import StringIO
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select, tuple_

from ..models import DailyReport, SourceScope, Store
from ..platforms.registry import PLATFORMS
from ..services.common import active_source_ids, audit, content_hash, fail, now, scoped
from .calculation import aggregate, grouped, period_grid
from .models import AnalyticsDaily, AnalyticsImport
from .sample import sample_rows
from .schemas import FIELDS, INDUSTRIES, ImportInput


def row_key(row):
    return row["outlet"], row["platform"], row["business_date"]


def normalized_rows(payload):
    return sorted((row.model_dump(mode="json") for row in payload.rows), key=row_key)


def existing_rows(session, actor, rows):
    keys = [(row["outlet"], row["platform"], date.fromisoformat(row["business_date"])) for row in rows]
    return {row_key({"outlet": item.outlet, "platform": item.platform, "business_date": item.business_date.isoformat()}): item
            for item in session.scalars(scoped(AnalyticsDaily, actor).where(
                tuple_(AnalyticsDaily.outlet, AnalyticsDaily.platform, AnalyticsDaily.business_date).in_(keys)))}


def preview_import(session, actor, payload):
    rows = normalized_rows(payload)
    existing = existing_rows(session, actor, rows)
    counts = {"insert_count": 0, "replace_count": 0, "unchanged_count": 0}
    states = []
    for row in rows:
        old = existing.get(row_key(row))
        states.append({"key": row_key(row), "version": old.version if old else 0,
                       "content_hash": old.content_hash if old else None})
        counts["insert_count" if old is None else "unchanged_count" if old.content_hash == content_hash(row) else "replace_count"] += 1
    return {"rows": rows, "content_hash": content_hash({"rows": rows, "states": states}), **counts}


def confirm_import(session, actor, payload):
    # Serialize mutations within the authenticated workspace, including preview checks.
    store = session.scalar(select(Store).where(Store.tenant_id == actor.tenant_id,
                                              Store.id == actor.store_id).with_for_update())
    if store is None:
        fail("ANALYTICS_STORE_NOT_FOUND", "当前门店不可用", 404)
    rows = normalized_rows(payload)
    payload_digest = content_hash(rows)
    receipt = session.scalar(scoped(AnalyticsImport, actor).where(AnalyticsImport.preview_hash == payload.expected_hash))
    if receipt is not None:
        if receipt.payload_hash != payload_digest:
            fail("ANALYTICS_IMPORT_CONFLICT", "确认内容与已预览报表不一致，请重新预览")
        return receipt.result
    preview = preview_import(session, actor, payload)
    if preview["content_hash"] != payload.expected_hash:
        fail("ANALYTICS_IMPORT_STALE", "报表内容或已保存数据已变化，请重新预览后确认")
    existing = existing_rows(session, actor, rows)
    for row in rows:
        old = existing.get(row_key(row))
        digest = content_hash(row)
        if old is not None and old.content_hash == digest:
            continue
        values = {"industry": row["industry"], "data": {field: row[field] for field in FIELDS},
                  "content_hash": digest, "updated_by": actor.user_id, "updated_at": now()}
        if old is None:
            session.add(AnalyticsDaily(tenant_id=actor.tenant_id, store_id=actor.store_id,
                outlet=row["outlet"], platform=row["platform"], business_date=date.fromisoformat(row["business_date"]),
                version=1, **values))
        else:
            for key, value in values.items():
                setattr(old, key, value)
            old.version += 1
    import_id = uuid4()
    result = {"import_id": str(import_id), "insert_count": preview["insert_count"],
              "replace_count": preview["replace_count"], "unchanged_count": preview["unchanged_count"]}
    session.add(AnalyticsImport(id=import_id, tenant_id=actor.tenant_id, store_id=actor.store_id,
        preview_hash=payload.expected_hash, payload_hash=payload_digest, result=result, imported_by=actor.user_id))
    audit(session, actor, "ANALYTICS_IMPORT", "analytics_import", import_id, details={
        "row_count": len(rows), **result, "rule_version": "analytics.2026-11.v1"})
    session.flush()
    return result


def query_dates(start_date=None, end_date=None):
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    try:
        end = date.fromisoformat(end_date) if end_date else today
        start = date.fromisoformat(start_date) if start_date else end - timedelta(days=29)
    except (ValueError, TypeError):
        fail("ANALYTICS_DATE_INVALID", "请选择有效的开始日期和结束日期", 422)
    if start > end or (end - start).days >= 366:
        fail("ANALYTICS_DATE_RANGE", "日期范围须为 1 至 366 天，开始日期不能晚于结束日期", 422)
    return start, end


def _live_rows(session, actor, start, end):
    store = session.scalar(select(Store).where(Store.tenant_id == actor.tenant_id, Store.id == actor.store_id))
    outlet = store.name if store else "本店"
    source_ids = active_source_ids(session, actor, platform="ALL", mode="LIVE")
    sources = {source.id: source for source in session.scalars(scoped(SourceScope, actor).where(SourceScope.id.in_(source_ids)))}
    rows = {}
    source_series = set()
    for source in sources.values():
        source_series.add((outlet, source.platform, "CATERING"))
    if source_ids:
        reports = session.scalars(scoped(DailyReport, actor).where(
            DailyReport.source_scope_id.in_(source_ids), DailyReport.business_date >= start,
            DailyReport.business_date <= end).distinct(DailyReport.source_scope_id, DailyReport.business_date)
            .order_by(DailyReport.source_scope_id, DailyReport.business_date, DailyReport.revision.desc()))
        metric_map = {"paid_sales_fen": "paid_gmv_fen", "paid_order_count": "paid_order_count",
                      "effective_verification_amount_fen": "verification_amount_fen",
                      "effective_verification_count": "verification_count"}
        for report in reports:
            source = sources[report.source_scope_id]
            row = {"business_date": report.business_date.isoformat(), "outlet": outlet,
                   "industry": "CATERING", "platform": source.platform, "_source": "PLATFORM",
                   "_as_of": report.data_as_of.isoformat(), "_partial_fields": []}
            for original, field in metric_map.items():
                metric = report.metrics.get(original, {})
                value = metric.get("value")
                if type(value) is int and value >= 0 and metric.get("quality") in ("COMPLETE", "PARTIAL"):
                    row[field] = value
                    if metric["quality"] == "PARTIAL":
                        row["_partial_fields"].append(field)
            rows[row_key(row)] = row
    imports = list(session.scalars(scoped(AnalyticsDaily, actor).where(
        AnalyticsDaily.business_date >= start, AnalyticsDaily.business_date <= end).limit(50001)))
    if len(imports) > 50000:
        fail("ANALYTICS_RANGE_TOO_LARGE", "经营记录较多，请缩小日期范围后重试", 422)
    imported_series = set(session.execute(scoped(AnalyticsDaily, actor)
        .with_only_columns(AnalyticsDaily.outlet, AnalyticsDaily.platform, AnalyticsDaily.industry).distinct()).all())
    for item in imports:
        key = item.outlet, item.platform, item.business_date.isoformat()
        row = rows.get(key, {})
        partial = set(row.get("_partial_fields", []))
        values = {field: item.data.get(field) for field in FIELDS if item.data.get(field) is not None}
        partial.difference_update(values)
        row.update(values)
        row.update(business_date=item.business_date.isoformat(), outlet=item.outlet, industry=item.industry,
                   platform=item.platform, _source="PLATFORM_AND_IMPORT" if row.get("_source") == "PLATFORM" else "IMPORT",
                   _as_of=max(row.get("_as_of") or "", item.updated_at.isoformat()), _partial_fields=sorted(partial))
        rows[key] = row
    imported_pairs = {(outlet, platform) for outlet, platform, _ in imported_series}
    # Imported outlet metadata takes precedence for the same connected series.
    series = {series for series in source_series if series[:2] not in imported_pairs} | imported_series
    return list(rows.values()), series


def _selection(session, actor, *, mode, platform, start_date, end_date, outlet, industry):
    if mode not in ("MOCK", "LIVE") or platform not in (*PLATFORMS, "ALL") or industry not in (*INDUSTRIES, "ALL"):
        fail("ANALYTICS_FILTER_INVALID", "请选择有效的数据模式、平台或行业", 422)
    start, end = query_dates(start_date, end_date)
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - (end - start)
    if mode == "MOCK":
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        rows = sample_rows(today)
        series = {(row["outlet"], row["platform"], row["industry"]) for row in rows}
    else:
        rows, series = _live_rows(session, actor, previous_start, end)
    filters = {"outlets": [{"outlet": name, "industry": value} for name, value in sorted({(name, value) for name, _, value in series})],
               "industries": [value for value in INDUSTRIES if any(item[2] == value for item in series)],
               "platforms": [value for value in PLATFORMS if any(item[1] == value for item in series)]}

    def include(row):
        return (platform == "ALL" or row["platform"] == platform) and (outlet == "ALL" or row["outlet"] == outlet) and (industry == "ALL" or row["industry"] == industry)

    selected = [row for row in rows if include(row)]
    selected_series = sorted({item for item in series if include({"outlet": item[0], "platform": item[1], "industry": item[2]})})
    # There is only one fact per outlet/platform/date; industry is metadata, not a second revenue source.
    series_by_pair = {(item[0], item[1]): item for item in selected_series}
    selected_series = sorted(series_by_pair.values())
    return start, end, previous_start, previous_end, selected, selected_series, filters


def dashboard(session, actor, *, mode="MOCK", platform="ALL", start_date=None, end_date=None, outlet="ALL", industry="ALL"):
    start, end, previous_start, previous_end, rows, series, filters = _selection(session, actor,
        mode=mode, platform=platform, start_date=start_date, end_date=end_date, outlet=outlet, industry=industry)
    actual = [row for row in rows if start.isoformat() <= row["business_date"] <= end.isoformat()]
    current = period_grid(rows, start, end, series)
    previous = period_grid(rows, previous_start, previous_end, series)
    try:
        summary = aggregate(current)
        comparison = aggregate(previous)
        daily = grouped(current, lambda row: row["business_date"])
        trend = []
        day = start
        while day <= end:
            trend.append({"date": day.isoformat(), "metrics": aggregate(daily[day.isoformat()])})
            day += timedelta(days=1)
        by_platform = grouped(current, lambda row: row["platform"])
        by_outlet = grouped(current, lambda row: (row["outlet"], row["industry"]))
        platform_breakdown = [{"platform": value, "metrics": aggregate(by_platform[value])}
                              for value in PLATFORMS if value in by_platform]
        outlet_breakdown = [{"outlet": name, "industry": value, "metrics": aggregate(group)}
                            for (name, value), group in sorted(by_outlet.items())]
    except ValueError as error:
        fail("ANALYTICS_AGGREGATE_RANGE", str(error), 422)
    timestamps = [row["_as_of"] for row in actual if row.get("_as_of")]
    warnings = []
    if mode == "MOCK":
        warnings.append("当前为滚动 90 天的餐饮门店示例数据，平台覆盖与费用均为演示假设，不代表真实接入权限或官方费率。")
    else:
        warnings.append("经营分析汇总本工作台导入报表与已接入平台事实；未采集的指标留空，平台权限决定实际可同步范围。")
    missing = len(current) - len(actual)
    if missing:
        warnings.append(f"所选范围缺少 {missing} 条门店平台日报；空缺日期保留未知，部分合计只反映已覆盖记录。")
    if not actual:
        warnings.append("所选范围没有可用经营记录，请调整筛选或导入真实日报。")
    warnings.append("退款率按支付归属订单计算；当期退付金额比可能包含往期订单。核销贡献与支付净流入均不等于结算到账或会计净利润。")
    return {"mode": mode, "start_date": start.isoformat(), "end_date": end.isoformat(),
        "comparison_start_date": previous_start.isoformat(), "comparison_end_date": previous_end.isoformat(),
        "source_label": "示例数据" if mode == "MOCK" else "真实报表 / 平台数据",
        "data_as_of": max(timestamps) if timestamps else None, "filters": filters,
        "summary": summary, "comparison": comparison, "trend": trend,
        "platform_breakdown": platform_breakdown, "outlet_breakdown": outlet_breakdown,
        "coverage": {"actual_rows": len(actual), "expected_rows": len(current), "missing_rows": missing,
                     "covered_days": len({row["business_date"] for row in actual}), "selected_days": (end - start).days + 1},
        "warnings": warnings, "rows_count": len(actual)}


def records(session, actor, **filters):
    start, end, _, _, rows, _, _ = _selection(session, actor, **filters)
    return sorted((row for row in rows if start.isoformat() <= row["business_date"] <= end.isoformat()), key=lambda row: (row["business_date"], row["outlet"], row["platform"]))
