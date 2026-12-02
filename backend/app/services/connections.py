from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import select

from ..douyin import CONTRACT_VERSION, HttpTransport, fixture_context
from ..models import ConnectionCheck, ConnectionVerification, SourceScope
from ..runtime.queue import enqueue, task_json
from ..platforms.registry import context_for
from .common import audit, connection_for, content_hash, fail, now, scope_values, scoped


def live_blockers(session, actor, connection, settings):
    if connection.platform != "DOUYIN_LIFE":
        return ["该平台当前仅开放本地 Mock；真实授权、传输及官方环境验收尚未完成"]
    blockers = []
    if settings.demo_only:
        blockers.append("当前部署为演示模式，不能连接真实商家")
    if not settings.douyin_client_key or not settings.douyin_client_secret:
        blockers.append("管理员尚未配置抖音应用凭据")
    if not connection.registered_account_id:
        blockers.append("尚未登记抖音商家账号")
    if not connection.bound_poi_id:
        blockers.append("尚未确认单店门店范围")
    for kind in ("ACCOUNT_SCOPE", "CONTRACT_ACCEPTANCE"):
        row = session.scalar(scoped(ConnectionVerification, actor).where(
            ConnectionVerification.connection_id == connection.id,
            ConnectionVerification.verification_type == kind,
            ConnectionVerification.provider_environment == "DOUYIN_PRODUCTION",
            ConnectionVerification.binding_version == connection.binding_version,
            ConnectionVerification.credential_version == settings.douyin_credential_version,
            ConnectionVerification.contract_version == CONTRACT_VERSION
        ).order_by(ConnectionVerification.verified_at.desc()).limit(1))
        if not row or row.result != "PASSED":
            blockers.append("真实账户范围尚未验收" if kind == "ACCOUNT_SCOPE" else "官方 API 契约尚未验收")
    # Wire encoding is deliberately gated until the adapter itself is verified.
    if not HttpTransport.live_ready:
        blockers.extend(HttpTransport.live_blockers)
    return blockers


def connection_json(session, actor, settings, *, platform="DOUYIN_LIFE"):
    connection = connection_for(session, actor, platform=platform)
    source = session.get(SourceScope, connection.active_source_scope_id) if connection.active_source_scope_id else None
    context = context_for(platform)
    blockers = live_blockers(session, actor, connection, settings)
    return {"id": str(connection.id), "platform": platform, "alias": connection.alias,
            "registered_account_id": connection.registered_account_id,
            "status": connection.status, "mode_version": connection.mode_version,
            "active_source": None if source is None else {
                "id": str(source.id), "platform": platform, "mode": "MOCK" if source.provider_environment == "LOCAL_MOCK" else "LIVE",
                "scenario": source.scenario, "business_date": str(source.fixture_business_date) if source.fixture_business_date else None,
                "as_of": context["as_of"] if source.provider_environment == "LOCAL_MOCK" else None,
                "dataset_version": source.dataset_version},
            "demo_only": settings.demo_only, "live_ready": not blockers,
            "live_blockers": blockers, "last_sync_at": str(connection.last_successful_sync_at) if connection.last_successful_sync_at else None}


def register(session, actor, settings, payload, *, platform="DOUYIN_LIFE"):
    connection = connection_for(session, actor, lock=True, platform=platform)
    account_id, alias = payload["account_id"].strip(), payload["alias"].strip()
    if not account_id or len(account_id) > 128 or not alias or len(alias) > 120:
        fail("INVALID_REGISTRATION", "请填写有效的账号标识与名称", 422)
    changed = connection.registered_account_id != account_id
    connection.alias, connection.registered_account_id = alias, account_id
    if changed:
        connection.binding_version += 1
        connection.mode_version += 1
        connection.status = "REGISTERED"
        connection.bound_poi_id = connection.order_account_id = connection.refund_account_id = None
        # Mock identities are synthetic, independently scoped and remain usable.
        current = session.get(SourceScope, connection.active_source_scope_id) if connection.active_source_scope_id else None
        if current and current.provider_environment != "LOCAL_MOCK":
            connection.active_source_scope_id = None
    audit(session, actor, "REGISTER_MERCHANT", "connection", connection.id, details={"binding_version": connection.binding_version})
    session.flush()
    return connection_json(session, actor, settings, platform=platform)


def start_demo(session, actor, settings, payload, *, trigger="mode_switch", platform="DOUYIN_LIFE"):
    if not settings.mock_enabled:
        fail("MOCK_DISABLED", "当前部署未开放演示")
    connection = connection_for(session, actor, lock=True, platform=platform)
    if payload["expected_mode_version"] != connection.mode_version:
        fail("MODE_VERSION_CONFLICT", "连接已更新，请刷新后再操作")
    scenario = payload.get("scenario", "normal")
    if scenario not in ("normal", "empty-store"):
        fail("SCENARIO_UNSUPPORTED", "不支持的演示场景", 422)
    context = context_for(platform)
    identity = str(uuid4())
    source = SourceScope(id=uuid4(), **scope_values(actor), connection_id=connection.id, platform=platform,
                         provider_environment="LOCAL_MOCK", binding_version=connection.binding_version,
                         order_account_id=context["account_id"], refund_account_id=context["account_id"], bound_poi_id=context["poi_id"],
                         dataset_version=context["dataset_version"] + "." + identity[:8], scenario=scenario,
                         contract_version=context["contract_version"], identity_hash=content_hash({"reset": identity, "scenario": scenario}),
                         fixture_business_date=date.fromisoformat(context["business_date"]))
    session.add(source)
    session.flush()
    connection.active_source_scope_id = source.id
    connection.mode_version += 1
    connection.status = "READY"
    task = enqueue(session, actor, connection, source, "sync_store", {"business_date": context["business_date"], "as_of": context["as_of"], "seed": True}, trigger)
    audit(session, actor, "START_DEMO", "source", source.id, source.id, {"scenario": scenario})
    session.flush()
    return task_json(task)


def check_connection(session, actor, settings, *, platform="DOUYIN_LIFE"):
    connection = connection_for(session, actor, lock=True, platform=platform)
    task = enqueue(session, actor, connection, None, "check_connection", {})
    audit(session, actor, "CHECK_CONNECTION", "task", task.id)
    session.flush()
    return task_json(task)


def switch_mode(session, actor, settings, payload, *, platform="DOUYIN_LIFE"):
    if payload["target_mode"] == "MOCK":
        return start_demo(session, actor, settings, {**payload, "scenario": "normal"}, platform=platform)
    connection = connection_for(session, actor, lock=True, platform=platform)
    if payload["expected_mode_version"] != connection.mode_version:
        fail("MODE_VERSION_CONFLICT", "连接已更新，请刷新后再操作")
    blockers = live_blockers(session, actor, connection, settings)
    check_id = payload.get("connection_check_id")
    check = session.get(ConnectionCheck, check_id) if check_id else None
    if (not check or check.connection_id != connection.id or check.tenant_id != actor.tenant_id
            or check.store_id != actor.store_id or check.binding_version != connection.binding_version
            or check.credential_version != settings.douyin_credential_version or check.result != "READY" or check.expires_at <= now()):
        blockers.append("需要五分钟内、同一绑定与凭据版本的成功连接检查")
    if blockers:
        fail("LIVE_NOT_READY", "；".join(blockers))
    source = SourceScope(id=uuid4(), **scope_values(actor), connection_id=connection.id, platform="DOUYIN_LIFE",
                         provider_environment="DOUYIN_PRODUCTION", binding_version=connection.binding_version,
                         order_account_id=connection.order_account_id, refund_account_id=connection.refund_account_id,
                         bound_poi_id=connection.bound_poi_id, contract_version=CONTRACT_VERSION,
                         identity_hash=content_hash({"binding": connection.binding_version, "account": connection.order_account_id, "poi": connection.bound_poi_id}))
    existing = session.scalar(scoped(SourceScope, actor).where(SourceScope.connection_id == connection.id, SourceScope.provider_environment == "DOUYIN_PRODUCTION", SourceScope.identity_hash == source.identity_hash))
    if existing:
        source = existing
    else:
        session.add(source)
        session.flush()
    connection.active_source_scope_id = source.id
    connection.mode_version += 1
    task = enqueue(session, actor, connection, source, "sync_store", {})
    audit(session, actor, "SWITCH_LIVE", "source", source.id, source.id)
    return task_json(task)
