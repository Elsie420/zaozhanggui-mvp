"""Database-backed active-source queries and daily platform fusion."""
from collections import defaultdict
from copy import deepcopy
from sqlalchemy import select

from ..models import DailyReport
from ..platforms.fusion import DEFINITIONS, aggregate_reports
from ..platforms.registry import PLATFORMS
from .common import active_source_ids, scoped
from .sync import report_json


def list_reports(session, actor, *, platform="DOUYIN_LIFE", mode=None):
    if platform == "ALL":
        # Fusion always has one explicit mode. No automatic Mock/Live union.
        mode = mode or "MOCK"
    sources = active_source_ids(session, actor, platform=platform, mode=mode)
    query = scoped(DailyReport, actor).where(DailyReport.source_scope_id.in_(sources))
    if platform != "ALL":
        return [report_json(session, r) for r in session.scalars(query.order_by(
            DailyReport.business_date.desc(), DailyReport.revision.desc()).limit(100))]
    # PostgreSQL DISTINCT ON keeps exactly one current-source revision per day.
    latest = query.with_only_columns(DailyReport.id).distinct(
        DailyReport.source_scope_id, DailyReport.business_date).order_by(
        DailyReport.source_scope_id, DailyReport.business_date, DailyReport.revision.desc()).subquery()
    rows = session.scalars(select(DailyReport).where(DailyReport.id.in_(select(latest.c.id)))
                           .order_by(DailyReport.business_date.desc()).limit(300))
    dates = defaultdict(list)
    for row in rows:
        report = report_json(session, row)
        # The current rule version verifies these definitions; unknown historical
        # versions are not silently certified for aggregation.
        report["metrics"] = deepcopy(report["metrics"])
        if row.rule_version == "2026-11-17.r1" and row.metric_schema_version == "2026-11-17.m1":
            for key, definition in DEFINITIONS.items():
                if key in report["metrics"]:
                    report["metrics"][key]["definition"] = definition
        dates[report["business_date"]].append(report)
    result = []
    for day in sorted(dates, reverse=True)[:100]:
        fused = aggregate_reports(dates[day], business_date=day, mode=mode, expected_platforms=PLATFORMS)
        qualities = [m["quality"] for k,m in fused["metrics"].items() if k in DEFINITIONS]
        quality = "COMPLETE" if all(q == "COMPLETE" for q in qualities) else "UNAVAILABLE" if all(q == "UNAVAILABLE" for q in qualities) else "PARTIAL"
        fused.update(id=f"fusion:{mode}:{day}", source_scope_id="ALL", as_of=None, revision=1,
                     quality=quality, insights=["按相同口径融合；各平台数据覆盖和截至时间见来源。"], explanation_mode="TEMPLATE")
        result.append(fused)
    return result
