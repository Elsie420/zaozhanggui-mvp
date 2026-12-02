"""Complete PostgreSQL 15 schema with explicit scope and version identities."""
from datetime import datetime, timezone
from uuid import uuid4
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from ..db import Base

TABLE_CLASSES = {
    "tenants": "Tenant", "users": "User", "stores": "Store", "memberships": "Membership", "auth_sessions": "AuthSession",
    "platform_connections": "PlatformConnection", "source_scopes": "SourceScope", "connection_checks": "ConnectionCheck",
    "connection_verifications": "ConnectionVerification", "sync_batches": "SyncBatch", "sync_partitions": "SyncPartition",
    "platform_products": "PlatformProduct", "platform_orders": "PlatformOrder", "order_items": "OrderItem",
    "platform_certificates": "PlatformCertificate", "verification_records": "VerificationRecord", "after_sale_orders": "AfterSaleOrder",
    "refund_items": "RefundItem", "package_inputs": "PackageInput", "cost_versions": "CostVersion", "daily_reports": "DailyReport",
    "package_drafts": "PackageDraft", "draft_versions": "DraftVersion", "draft_confirmations": "DraftConfirmation",
    "draft_exports": "DraftExport", "tasks": "TaskRow", "task_runs": "TaskRun", "task_events": "TaskEvent",
    "tool_invocations": "ToolInvocation", "model_usage": "ModelUsage", "audit_logs": "AuditLog", "idempotency_keys": "IdempotencyKey",
    "report_schedules": "ReportSchedule", "schedule_runs": "ScheduleRun", "notifications": "Notification", "worker_heartbeats": "WorkerHeartbeat",
}

def now():
    return datetime.now(timezone.utc)

def col(name, kind, nullable=False, default=None, server=None):
    kw = {"nullable": nullable}
    if default is not None:
        kw["default"] = default
    if server is not None:
        kw["server_default"] = sa.text(server)
    return sa.Column(name, kind, **kw)

def uid(name, nullable=False):
    return col(name, sa.Uuid(as_uuid=True), nullable)

def string(name, size=128, nullable=False, default=None):
    return col(name, sa.String(size), nullable, default, repr(default) if default is not None else None)

def integer(name, nullable=False, default=None):
    return col(name, sa.Integer, nullable, default, str(default) if default is not None else None)

def big(name, nullable=False, default=None):
    return col(name, sa.BigInteger, nullable, default, str(default) if default is not None else None)

def moment(name, nullable=False, default_now=False):
    return col(name, sa.DateTime(timezone=True), nullable, now if default_now else None, "now()" if default_now else None)

def js(name, nullable=False, array=False, default=False):
    return col(name, JSONB, nullable, (list if array else dict) if default else None,
               ("'[]'::jsonb" if array else "'{}'::jsonb") if default else None)

def hashcol(name, nullable=False):
    return col(name, sa.CHAR(64), nullable)

def check(table, purpose, expression):
    table.append_constraint(sa.CheckConstraint(expression, name=f"ck_{table.name}_{purpose}"))

def enum(table, name, values):
    check(table, name, f'"{name}" IN ({", ".join(repr(v) for v in values.split())})')

def unique(table, purpose, *names):
    table.append_constraint(sa.UniqueConstraint(*names, name=f"uq_{table.name}_{purpose}"))

def fk(table, purpose, names, target, refs=None, deferred=False):
    table.append_constraint(sa.ForeignKeyConstraint(names, [f"{target}.{n}" for n in (refs or names)],
        name=f"fk_{table.name}_{purpose}", ondelete="RESTRICT", deferrable=True if deferred else None,
        initially="DEFERRED" if deferred else None))

def scope_fk(table, field, target, source=True, extra=(), target_field="id", deferred=False):
    prefix = ["tenant_id", "store_id"] + (["source_scope_id"] if source else [])
    fk(table, field + ("_s" if source else "_t"), prefix + list(extra) + [field], target,
       prefix + list(extra) + [target_field], deferred)

def idx(table, purpose, *names, unique_index=False, where=None):
    expressions = [table.c[n[:-5]].desc() if n.endswith(" DESC") else table.c[n] for n in names]
    sa.Index(f"ix_{table.name}_{purpose}", *expressions, unique=unique_index,
             postgresql_where=sa.text(where) if where else None)

def table(name, *fields, mutable=False, scope=None):
    base = [sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, default=uuid4), moment("created_at", default_now=True)]
    if mutable:
        base += [sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, default=now, onupdate=now, server_default=sa.text("now()")), big("row_version", default=1)]
    if scope:
        base += [uid("tenant_id"), uid("store_id")]
        if scope == "S":
            base += [uid("source_scope_id")]
    result = sa.Table(name, Base.metadata, *base, *fields)
    if mutable:
        check(result, "row_version", "row_version > 0")
    if scope:
        fk(result, "store", ["tenant_id", "store_id"], "stores", ["tenant_id", "id"])
        unique(result, "tenant_store_id", "tenant_id", "store_id", "id")
        if scope == "S":
            fk(result, "source", ["tenant_id", "store_id", "source_scope_id"], "source_scopes", ["tenant_id", "store_id", "id"])
            unique(result, "scope_id", "tenant_id", "store_id", "source_scope_id", "id")
    for c in result.c:
        if isinstance(c.type, JSONB):
            check(result, f"{c.name}_structure", f"{c.name} IS NULL OR jsonb_typeof({c.name}) IN ('object','array')")
        if isinstance(c.type, sa.CHAR) and c.type.length == 64:
            check(result, f"{c.name}_sha256", f"{c.name} IS NULL OR {c.name} ~ '^[0-9a-f]{{64}}$'")
    return result

tenants = table("tenants", string("name", 120), string("status", 32, default="ACTIVE"), mutable=True)
enum(tenants, "status", "ACTIVE SUSPENDED")
users = table("users", string("login_name", 120), string("display_name", 80), col("password_hash", sa.Text), string("system_role", 16, default="NONE"), string("status", 16), moment("password_changed_at"), mutable=True)
unique(users, "login_name", "login_name")
enum(users, "system_role", "NONE ADMIN")
enum(users, "status", "ACTIVE DISABLED")
check(users, "login_name_normalized", "login_name = lower(login_name) AND length(trim(login_name)) > 0")
stores = table("stores", uid("tenant_id"), string("name", 120), string("timezone", 64), string("status", 16), integer("default_target_margin_bps", default=4500), col("daily_model_budget_yuan", sa.Numeric(20, 8), default=5, server="5"), mutable=True)
fk(stores, "tenant", ["tenant_id"], "tenants", ["id"])
unique(stores, "tenant_id", "tenant_id", "id")
idx(stores, "active_tenant", "tenant_id", unique_index=True, where="status='ACTIVE'")
enum(stores, "timezone", "Asia/Shanghai")
enum(stores, "status", "ACTIVE INACTIVE")
check(stores, "margin", "default_target_margin_bps BETWEEN 0 AND 9999")
check(stores, "budget", "daily_model_budget_yuan >= 0")
memberships = table("memberships", uid("user_id"), string("role", 16), string("status", 16), mutable=True, scope="T")
fk(memberships, "user", ["user_id"], "users", ["id"])
unique(memberships, "store_user", "tenant_id", "store_id", "user_id")
unique(memberships, "store_user_id", "tenant_id", "store_id", "user_id", "id")
idx(memberships, "active_owner", "tenant_id", unique_index=True, where="role='OWNER' AND status='ACTIVE'")
enum(memberships, "role", "OWNER")
enum(memberships, "status", "ACTIVE REVOKED")
sessions = table("auth_sessions", uid("user_id"), string("privilege_mode", 16), uid("tenant_id", True), uid("store_id", True), uid("membership_id", True), hashcol("token_hash"), hashcol("csrf_hash"), moment("expires_at"), moment("last_seen_at", True), moment("revoked_at", True), mutable=True)
fk(sessions, "user", ["user_id"], "users", ["id"])
fk(sessions, "membership_user", ["tenant_id", "store_id", "user_id", "membership_id"], "memberships", ["tenant_id", "store_id", "user_id", "id"])
unique(sessions, "token_hash", "token_hash")
enum(sessions, "privilege_mode", "OWNER ADMIN")
check(sessions, "privilege_scope", "(privilege_mode='OWNER' AND tenant_id IS NOT NULL AND store_id IS NOT NULL AND membership_id IS NOT NULL) OR (privilege_mode='ADMIN' AND tenant_id IS NULL AND store_id IS NULL AND membership_id IS NULL)")
check(sessions, "expires", "expires_at > created_at")
idx(sessions, "expires", "expires_at")
idx(sessions, "user_revoked", "user_id", "revoked_at")
connections = table("platform_connections", string("platform", 32), string("alias", 120), string("registered_account_id", nullable=True), string("bound_poi_id", nullable=True), string("order_account_id", nullable=True), string("refund_account_id", nullable=True), big("binding_version", default=1), big("mode_version", default=1), string("credential_version", 64, True), string("status", 32), uid("active_source_scope_id", True), moment("last_successful_sync_at", True), mutable=True, scope="T")
enum(connections, "platform", "DOUYIN_LIFE MEITUAN_CATERING TAOBAO_SHANGOU_INSTORE")
enum(connections, "status", "REGISTERED CHECKING NEED_AUTH PERMISSION_MISSING UNSUPPORTED_ACCOUNT CHECK_FAILED READY DEGRADED DISCONNECTED")
check(connections, "versions", "binding_version > 0 AND mode_version > 0")
unique(connections, "store_platform", "tenant_id", "store_id", "platform")
unique(connections, "platform_id", "tenant_id", "store_id", "platform", "id")
sources = table("source_scopes", uid("connection_id"), string("platform", 32), string("provider_environment", 32), big("binding_version"), string("order_account_id"), string("refund_account_id"), string("bound_poi_id"), string("dataset_version", 80, True), string("scenario", 80, True), string("contract_version", 64), hashcol("identity_hash"), col("fixture_business_date", sa.Date, True), scope="T")
scope_fk(sources, "connection_id", "platform_connections", source=False)
enum(sources, "platform", "DOUYIN_LIFE MEITUAN_CATERING TAOBAO_SHANGOU_INSTORE")
fk(sources, "connection_platform", ["tenant_id", "store_id", "platform", "connection_id"], "platform_connections", ["tenant_id", "store_id", "platform", "id"])
enum(sources, "provider_environment", "LOCAL_MOCK DOUYIN_PRODUCTION DOUYIN_OFFICIAL_TEST")
check(sources, "binding_version", "binding_version > 0")
check(sources, "environment_identity", "(provider_environment='LOCAL_MOCK' AND dataset_version IS NOT NULL AND scenario IS NOT NULL) OR (provider_environment<>'LOCAL_MOCK' AND dataset_version IS NULL AND scenario IS NULL AND fixture_business_date IS NULL)")
check(sources, "platform_environment", "platform='DOUYIN_LIFE' OR provider_environment='LOCAL_MOCK'")
unique(sources, "connection_identity", "tenant_id", "store_id", "connection_id", "provider_environment", "identity_hash")
unique(sources, "connection_id", "tenant_id", "store_id", "connection_id", "id")
unique(sources, "order_account", "tenant_id", "store_id", "id", "order_account_id")
fk(connections, "active_source", ["tenant_id", "store_id", "id", "active_source_scope_id"], "source_scopes", ["tenant_id", "store_id", "connection_id", "id"])
checks = table("connection_checks", uid("connection_id"), uid("task_id"), big("binding_version"), string("credential_version", 64), string("result", 32), js("capabilities"), js("candidate_pois", array=True), js("account_scope"), moment("completed_at"), moment("expires_at"), scope="T")
scope_fk(checks, "connection_id", "platform_connections", source=False)
scope_fk(checks, "task_id", "tasks", source=False)
unique(checks, "task", "task_id")
enum(checks, "result", "READY NEED_AUTH PERMISSION_MISSING UNSUPPORTED_ACCOUNT CHECK_FAILED")
check(checks, "expiry", "expires_at = completed_at + interval '5 minutes' AND binding_version > 0")
idx(checks, "connection_completed", "tenant_id", "store_id", "connection_id", "completed_at DESC")
verifications = table("connection_verifications", uid("connection_id"), string("verification_type", 32), string("provider_environment", 32), big("binding_version"), string("credential_version", 64), string("contract_version", 64), string("result", 16), js("evidence_refs", array=True), js("capability_results"), uid("verified_by"), moment("verified_at"), uid("supersedes_id", True), scope="T")
scope_fk(verifications, "connection_id", "platform_connections", source=False)
scope_fk(verifications, "supersedes_id", "connection_verifications", source=False)
fk(verifications, "verified_by", ["verified_by"], "users", ["id"])
enum(verifications, "verification_type", "ACCOUNT_SCOPE CONTRACT_ACCEPTANCE")
enum(verifications, "provider_environment", "LOCAL_MOCK DOUYIN_PRODUCTION DOUYIN_OFFICIAL_TEST")
enum(verifications, "result", "PASSED FAILED REVOKED")
check(verifications, "binding_version", "binding_version > 0")
idx(verifications, "connection_verified", "tenant_id", "store_id", "connection_id", "verification_type", "verified_at DESC")

workers = table("worker_heartbeats", string("instance_key"), string("deployment_version"), moment("started_at"), moment("heartbeat_at"), string("status", 16), js("capabilities"), mutable=True)
unique(workers, "instance", "instance_key")
enum(workers, "status", "RUNNING STOPPING STOPPED")
idx(workers, "health", "status", "heartbeat_at")
tasks = table("tasks", uid("request_id"), string("goal", 2000), string("status", 32, default="queued"), col("result", sa.Text, True),
              uid("tenant_id", True), uid("store_id", True), uid("source_scope_id", True), string("task_type", 32, default="legacy_echo"),
              uid("connection_id", True), big("binding_version", True), big("mode_version", True), uid("requested_by", True),
              string("trigger", 16, default="legacy"), uid("parent_task_id", True), js("input_snapshot", default=True), js("checkpoint", default=True),
              string("rule_version", 64, True), string("contract_version", 64, True), integer("execution_timeout_seconds", default=180),
              moment("deadline_at", True), moment("not_before", default_now=True), integer("attempt_count", default=0), integer("takeover_count", default=0),
              big("lease_version", default=0), big("last_event_seq", default=0), uid("lease_owner", True), moment("lease_expires_at", True),
              moment("heartbeat_at", True), moment("cancel_requested_at", True), integer("tool_call_limit", default=200), integer("tool_calls_used", default=0),
              js("result_ref", True), string("error_code", 64, True), string("error_message", 1000, True), mutable=True)
unique(tasks, "tenant_store_id", "tenant_id", "store_id", "id")
unique(tasks, "scope_id", "tenant_id", "store_id", "source_scope_id", "id")
fk(tasks, "store", ["tenant_id", "store_id"], "stores", ["tenant_id", "id"])
fk(tasks, "source", ["tenant_id", "store_id", "source_scope_id"], "source_scopes", ["tenant_id", "store_id", "id"])
scope_fk(tasks, "connection_id", "platform_connections", source=False)
fk(tasks, "source_connection", ["tenant_id", "store_id", "connection_id", "source_scope_id"], "source_scopes", ["tenant_id", "store_id", "connection_id", "id"])
scope_fk(tasks, "parent_task_id", "tasks", source=False)
scope_fk(tasks, "parent_task_id", "tasks")
fk(tasks, "requested_by", ["requested_by"], "users", ["id"])
fk(tasks, "lease_owner", ["lease_owner"], "worker_heartbeats", ["id"])
enum(tasks, "task_type", "legacy_echo check_connection sync_store build_daily_report propose_package")
enum(tasks, "trigger", "manual schedule mode_switch backfill legacy")
enum(tasks, "status", "queued running succeeded partial failed cancelled timed_out blocked")
check(tasks, "scope", "(task_type='legacy_echo' AND tenant_id IS NULL AND store_id IS NULL AND source_scope_id IS NULL AND connection_id IS NULL AND trigger='legacy') OR (task_type<>'legacy_echo' AND tenant_id IS NOT NULL AND store_id IS NOT NULL AND connection_id IS NOT NULL AND binding_version > 0 AND mode_version > 0 AND rule_version IS NOT NULL AND contract_version IS NOT NULL AND trigger<>'legacy' AND (task_type='check_connection' OR source_scope_id IS NOT NULL))")
check(tasks, "business_versions", "task_type='legacy_echo' OR (binding_version IS NOT NULL AND mode_version IS NOT NULL)")
check(tasks, "manual_user", "trigger<>'manual' OR requested_by IS NOT NULL")
check(tasks, "limits", "execution_timeout_seconds > 0 AND attempt_count >= 0 AND takeover_count BETWEEN 0 AND 2 AND lease_version >= 0 AND last_event_seq >= 0 AND tool_call_limit >= 0 AND tool_calls_used BETWEEN 0 AND tool_call_limit")
check(tasks, "running_lease", "task_type='legacy_echo' OR status<>'running' OR (lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL AND heartbeat_at IS NOT NULL AND deadline_at IS NOT NULL)")
idx(tasks, "request_id", "request_id")
idx(tasks, "status", "status")
idx(tasks, "queue", "not_before", "created_at", "id", where="status='queued'")
idx(tasks, "expired_lease", "lease_expires_at", where="status='running'")
idx(tasks, "scope_created", "tenant_id", "store_id", "source_scope_id", "created_at DESC")
runs = table("task_runs", uid("source_scope_id", True), uid("task_id"), integer("attempt_no"), uid("worker_id"), big("lease_version"),
             string("status", 16), moment("started_at"), moment("deadline_at"), moment("heartbeat_at"), moment("lease_expires_at"), moment("finished_at", True), string("error_code", 64, True), scope="T")
scope_fk(runs, "task_id", "tasks", source=False)
scope_fk(runs, "task_id", "tasks")
fk(runs, "worker", ["worker_id"], "worker_heartbeats", ["id"])
unique(runs, "task_attempt", "task_id", "attempt_no")
unique(runs, "task_lease", "task_id", "lease_version")
unique(runs, "task_id", "tenant_id", "store_id", "task_id", "id")
unique(runs, "scope_task_id", "tenant_id", "store_id", "source_scope_id", "task_id", "id")
enum(runs, "status", "RUNNING SUCCEEDED PARTIAL FAILED LOST_LEASE CANCELLED TIMED_OUT")
check(runs, "attempt", "attempt_no >= 1 AND lease_version > 0 AND deadline_at > started_at")
# S candidate key is also needed for partitions that do not repeat task_id.
unique(runs, "scope_id", "tenant_id", "store_id", "source_scope_id", "id")
events = table("task_events", uid("source_scope_id", True), uid("task_id"), big("event_seq"), string("event_type", 64), js("payload"), uid("task_run_id", True), scope="T")
scope_fk(events, "task_id", "tasks", source=False)
scope_fk(events, "task_id", "tasks")
scope_fk(events, "task_run_id", "task_runs", source=False, extra=("task_id",))
scope_fk(events, "task_run_id", "task_runs", extra=("task_id",))
unique(events, "task_sequence", "task_id", "event_seq")
check(events, "sequence", "event_seq > 0")
check(events, "payload_size", "octet_length(payload::text) <= 16384")
tools = table("tool_invocations", uid("source_scope_id", True), uid("task_id"), uid("task_run_id"), integer("call_seq"), integer("attempt_no"), string("tool_name", 64),
              js("input_summary"), js("output_summary"), string("status", 16), big("duration_ms"), integer("http_status", True), string("provider_error_code", nullable=True), string("platform_logid", nullable=True), scope="T")
scope_fk(tools, "task_id", "tasks", source=False)
scope_fk(tools, "task_id", "tasks")
scope_fk(tools, "task_run_id", "task_runs", source=False, extra=("task_id",))
scope_fk(tools, "task_run_id", "task_runs", extra=("task_id",))
unique(tools, "run_call_attempt", "task_run_id", "call_seq", "attempt_no")
enum(tools, "status", "SUCCEEDED FAILED TIMED_OUT")
check(tools, "counts", "call_seq > 0 AND attempt_no > 0 AND duration_ms >= 0")
check(tools, "summary_size", "octet_length(input_summary::text) + octet_length(output_summary::text) <= 16384")
idx(tools, "task_created", "task_id", "created_at")
batches = table("sync_batches", uid("task_id"), big("binding_version"), moment("requested_from"), moment("requested_to"), string("status", 16),
                string("contract_version", 64), js("coverage"), moment("started_at"), moment("finished_at", True), mutable=True, scope="S")
scope_fk(batches, "task_id", "tasks")
unique(batches, "task", "task_id")
unique(batches, "scope_task_id", "tenant_id", "store_id", "source_scope_id", "task_id", "id")
enum(batches, "status", "RUNNING COMPLETE PARTIAL FAILED CANCELLED")
check(batches, "window", "requested_from < requested_to AND binding_version > 0")
idx(batches, "scope_created", "tenant_id", "store_id", "source_scope_id", "created_at DESC")
partitions = table("sync_partitions", uid("batch_id"), string("endpoint", 32), string("query_basis", 32), moment("window_start"), moment("window_end"), string("status", 16),
                   js("checkpoint"), moment("successful_watermark", True), big("rows_seen", default=0), big("rows_upserted", default=0), big("pages_committed", default=0),
                   big("lease_version", default=0), uid("task_run_id", True), moment("lease_expires_at", True), js("quality_issues", array=True, default=True),
                   js("conflicts", array=True, default=True), string("error_code", nullable=True), string("platform_logid", nullable=True), mutable=True, scope="S")
scope_fk(partitions, "batch_id", "sync_batches")
scope_fk(partitions, "task_run_id", "task_runs")
enum(partitions, "endpoint", "PRODUCTS ORDERS VERIFICATIONS AFTER_SALES")
enum(partitions, "query_basis", "SNAPSHOT CREATED_AT UPDATED_AT VERIFIED_AT REFUND_COMPLETED_AT")
enum(partitions, "status", "QUEUED RUNNING COMPLETE PARTIAL FAILED CANCELLED")
check(partitions, "window_counts", "window_start < window_end AND rows_seen >= 0 AND rows_upserted >= 0 AND pages_committed >= 0 AND lease_version >= 0")
unique(partitions, "batch_window", "batch_id", "endpoint", "query_basis", "window_start", "window_end")
idx(partitions, "running_window", "tenant_id", "store_id", "source_scope_id", "endpoint", "query_basis", "window_start", "window_end", unique_index=True, where="status='RUNNING'")

def fact(name, *fields):
    t = table(name, uid("last_seen_batch_id"), moment("platform_updated_at", True), moment("observed_at"), js("raw_minimal", True), moment("raw_expires_at", True),
              js("quality_issues", array=True, default=True), hashcol("normalized_hash"), *fields, mutable=True, scope="S")
    scope_fk(t, "last_seen_batch_id", "sync_batches")
    check(t, "raw_expiry", "raw_minimal IS NULL OR raw_expires_at IS NOT NULL")
    return t

products = fact("platform_products", string("platform_product_id"), string("platform_sku_id", nullable=True), string("name", 300, True), string("product_type_raw", 64, True),
                string("status_raw", 64, True), string("support_status", 32), col("visible", sa.Boolean, default=True, server="true"), js("details"))
unique(products, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_product_id")
enum(products, "support_status", "SUPPORTED NEEDS_MAPPING UNSUPPORTED")
idx(products, "support_visible", "source_scope_id", "support_status", "visible")
orders = fact("platform_orders", string("platform_order_id"), string("merchant_account_id"), string("status_raw", 64, True), string("order_type_raw", 64, True),
              moment("ordered_at", True), moment("paid_at", True), big("paid_amount_fen", True), integer("quantity", True), string("payment_fact_quality", 16))
unique(orders, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_order_id")
fk(orders, "source_account", ["tenant_id", "store_id", "source_scope_id", "merchant_account_id"], "source_scopes", ["tenant_id", "store_id", "id", "order_account_id"])
enum(orders, "payment_fact_quality", "COMPLETE PARTIAL UNAVAILABLE")
check(orders, "amount_quantity", "(paid_amount_fen IS NULL OR paid_amount_fen >= 0) AND (quantity IS NULL OR quantity >= 0)")
idx(orders, "scope_paid", "tenant_id", "store_id", "source_scope_id", "paid_at")
idx(orders, "source_updated", "source_scope_id", "platform_updated_at")
items = fact("order_items", uid("order_id"), hashcol("item_key"), string("platform_product_id"), string("platform_sku_id", nullable=True), uid("product_id", True), string("name_snapshot", 300, True), integer("quantity"))
scope_fk(items, "order_id", "platform_orders")
scope_fk(items, "product_id", "platform_products")
unique(items, "order_item", "order_id", "item_key")
unique(items, "scope_order_id", "tenant_id", "store_id", "source_scope_id", "order_id", "id")
check(items, "quantity", "quantity > 0")
certificates = fact("platform_certificates", string("platform_certificate_id"), uid("order_id"), string("platform_order_item_id", nullable=True), uid("order_item_id", True), string("item_status_raw", 64, True), moment("item_updated_at", True))
scope_fk(certificates, "order_id", "platform_orders")
scope_fk(certificates, "order_item_id", "order_items", extra=("order_id",))
unique(certificates, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_certificate_id")
idx(certificates, "source_order", "source_scope_id", "order_id")
verify_records = fact("verification_records", string("platform_verify_id"), string("platform_certificate_id", nullable=True), uid("certificate_id", True), string("verified_poi_id"),
                      moment("verified_at", True), big("amount_fen", True), string("status_raw", 64, True), string("effective_status", 16))
scope_fk(verify_records, "certificate_id", "platform_certificates")
unique(verify_records, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_verify_id")
enum(verify_records, "effective_status", "EFFECTIVE CANCELLED UNKNOWN")
check(verify_records, "amount", "amount_fen IS NULL OR amount_fen >= 0")
idx(verify_records, "scope_verified", "tenant_id", "store_id", "source_scope_id", "verified_at", "effective_status")
after_sales = fact("after_sale_orders", string("platform_after_sale_id"), string("platform_order_id", nullable=True), uid("order_id", True), string("status_raw", 64, True), string("normalized_status", 16),
                   col("completed_business_date", sa.Date, True), js("completed_date_evidence"), string("date_membership_quality", 16), js("amount_raw", True))
scope_fk(after_sales, "order_id", "platform_orders")
unique(after_sales, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_after_sale_id")
enum(after_sales, "normalized_status", "SUCCESS PENDING FAILED UNKNOWN")
enum(after_sales, "date_membership_quality", "COMPLETE PARTIAL UNAVAILABLE")
idx(after_sales, "source_completed", "source_scope_id", "completed_business_date", "normalized_status")
refunds = fact("refund_items", uid("after_sale_id"), string("platform_refund_id"), string("status_raw", 64, True), js("amount_raw", True), js("time_raw", True))
scope_fk(refunds, "after_sale_id", "after_sale_orders")
unique(refunds, "platform_id", "tenant_id", "store_id", "source_scope_id", "platform_refund_id")
idx(refunds, "source_after_sale", "source_scope_id", "after_sale_id")

inputs = table("package_inputs", uid("product_id"), big("input_version"), string("package_kind", 32), string("platform_sku_id", nullable=True), js("sku_evidence"),
               js("package_content"), hashcol("input_hash"), uid("confirmed_by"), moment("confirmed_at"), string("source_kind", 32), scope="S")
scope_fk(inputs, "product_id", "platform_products")
fk(inputs, "confirmed_by", ["confirmed_by"], "users", ["id"])
unique(inputs, "product_version", "product_id", "input_version")
unique(inputs, "scope_product_id", "tenant_id", "store_id", "source_scope_id", "product_id", "id")
enum(inputs, "package_kind", "SINGLE_SKU_CONFIRMED INTERNAL_UNMAPPED")
enum(inputs, "source_kind", "OWNER_INPUT EXAMPLE_OWNER_INPUT")
check(inputs, "version", "input_version > 0")
check(inputs, "sku_mapping", "package_kind<>'INTERNAL_UNMAPPED' OR platform_sku_id IS NULL")
idx(inputs, "source_product_version", "source_scope_id", "product_id", "input_version DESC")
costs = table("cost_versions", uid("product_id"), uid("package_input_id"), big("cost_version"), js("ingredient_costs"), big("packaging_cost_fen"), big("total_cost_fen"),
              big("reference_price_fen"), integer("target_margin_bps"), col("applicable_from", sa.Date), uid("confirmed_by"), moment("confirmed_at"), hashcol("input_hash"), string("source_kind", 32), scope="S")
scope_fk(costs, "product_id", "platform_products")
scope_fk(costs, "package_input_id", "package_inputs", extra=("product_id",))
fk(costs, "confirmed_by", ["confirmed_by"], "users", ["id"])
unique(costs, "product_version", "product_id", "cost_version")
unique(costs, "scope_product_input_id", "tenant_id", "store_id", "source_scope_id", "product_id", "package_input_id", "id")
enum(costs, "source_kind", "OWNER_INPUT EXAMPLE_OWNER_INPUT")
check(costs, "amounts", "cost_version > 0 AND packaging_cost_fen >= 0 AND total_cost_fen >= 0 AND reference_price_fen > 0 AND target_margin_bps BETWEEN 0 AND 9999")
idx(costs, "source_product_version", "source_scope_id", "product_id", "cost_version DESC")
reports = table("daily_reports", col("business_date", sa.Date), big("revision"), uid("task_id"), string("metric_schema_version", 64), string("rule_version", 64), js("metrics"),
                string("overall_quality", 16), js("evidence"), moment("data_as_of"), string("summary_mode", 16), col("summary", sa.Text), js("facts", array=True, default=True), js("suggestions", array=True, default=True), scope="S")
scope_fk(reports, "task_id", "tasks")
unique(reports, "task", "task_id")
unique(reports, "scope_date_revision", "tenant_id", "store_id", "source_scope_id", "business_date", "revision")
enum(reports, "overall_quality", "COMPLETE PARTIAL")
enum(reports, "summary_mode", "TEMPLATE LLM")
check(reports, "revision", "revision > 0")
check(reports, "summary_items", "jsonb_typeof(facts)='array' AND jsonb_array_length(facts) <= 3 AND jsonb_typeof(suggestions)='array' AND jsonb_array_length(suggestions) <= 1")
drafts = table("package_drafts", uid("product_id"), uid("origin_task_id"), big("current_version"), string("status", 16), uid("current_confirmation_id", True), mutable=True, scope="S")
scope_fk(drafts, "product_id", "platform_products")
scope_fk(drafts, "origin_task_id", "tasks")
unique(drafts, "scope_product_id", "tenant_id", "store_id", "source_scope_id", "product_id", "id")
enum(drafts, "status", "DRAFT VALIDATED CONFIRMED REJECTED")
check(drafts, "current_version", "current_version > 0")
check(drafts, "confirmation_status", "(status='CONFIRMED') = (current_confirmation_id IS NOT NULL)")
idx(drafts, "source_product_updated", "source_scope_id", "product_id", "updated_at DESC")
versions = table("draft_versions", uid("draft_id"), uid("product_id"), big("version"), uid("package_input_id"), uid("cost_version_id"), hashcol("input_hash"), hashcol("content_hash"),
                 string("rule_version", 64), string("title", 60), col("description", sa.Text), js("content"), big("proposed_price_fen"), big("minimum_price_fen"),
                 string("validation_status", 16), js("validation_result"), string("author_type", 16), uid("author_user_id", True), string("summary_mode", 16), scope="S")
scope_fk(versions, "draft_id", "package_drafts", extra=("product_id",))
scope_fk(versions, "product_id", "platform_products")
scope_fk(versions, "package_input_id", "package_inputs", extra=("product_id",))
scope_fk(versions, "cost_version_id", "cost_versions", extra=("product_id", "package_input_id"))
fk(versions, "author_user", ["author_user_id"], "users", ["id"])
unique(versions, "draft_version", "draft_id", "version")
unique(versions, "scope_draft_product_version", "tenant_id", "store_id", "source_scope_id", "draft_id", "product_id", "version")
unique(versions, "scope_draft_version_identity", "tenant_id", "store_id", "source_scope_id", "draft_id", "version", "id", "content_hash")
unique(versions, "scope_draft_id", "tenant_id", "store_id", "source_scope_id", "draft_id", "id")
enum(versions, "validation_status", "PASSED FAILED")
enum(versions, "author_type", "OWNER AGENT")
enum(versions, "summary_mode", "TEMPLATE LLM OWNER_EDIT")
check(versions, "version_prices", "version > 0 AND proposed_price_fen > 0 AND minimum_price_fen > 0")
check(versions, "description", "length(description) <= 4000")
check(versions, "owner_user", "author_type<>'OWNER' OR author_user_id IS NOT NULL")
check(versions, "passed_price", "validation_status<>'PASSED' OR proposed_price_fen >= minimum_price_fen")
fk(drafts, "current_version", ["tenant_id", "store_id", "source_scope_id", "id", "product_id", "current_version"], "draft_versions", ["tenant_id", "store_id", "source_scope_id", "draft_id", "product_id", "version"], deferred=True)
confirmations = table("draft_confirmations", uid("draft_id"), uid("draft_version_id"), big("confirmed_version"), hashcol("content_hash"), uid("confirmed_by"), moment("confirmed_at"), scope="S")
scope_fk(confirmations, "draft_id", "package_drafts")
fk(confirmations, "version_content", ["tenant_id", "store_id", "source_scope_id", "draft_id", "confirmed_version", "draft_version_id", "content_hash"], "draft_versions", ["tenant_id", "store_id", "source_scope_id", "draft_id", "version", "id", "content_hash"])
fk(confirmations, "confirmed_by", ["confirmed_by"], "users", ["id"])
unique(confirmations, "version", "draft_version_id")
unique(confirmations, "scope_draft_version_id", "tenant_id", "store_id", "source_scope_id", "draft_id", "draft_version_id", "id")
unique(confirmations, "scope_draft_current_id", "tenant_id", "store_id", "source_scope_id", "draft_id", "confirmed_version", "id")
check(confirmations, "version", "confirmed_version > 0")
fk(drafts, "current_confirmation", ["tenant_id", "store_id", "source_scope_id", "id", "current_version", "current_confirmation_id"], "draft_confirmations", ["tenant_id", "store_id", "source_scope_id", "draft_id", "confirmed_version", "id"], deferred=True)
exports = table("draft_exports", uid("draft_id"), uid("draft_version_id"), uid("confirmation_id"), string("format", 16), string("filename", 240), col("content", sa.Text), hashcol("content_sha256"), uid("exported_by"), scope="S")
scope_fk(exports, "draft_id", "package_drafts")
scope_fk(exports, "draft_version_id", "draft_versions", extra=("draft_id",))
scope_fk(exports, "confirmation_id", "draft_confirmations", extra=("draft_id", "draft_version_id"))
fk(exports, "exported_by", ["exported_by"], "users", ["id"])
unique(exports, "confirmation_format", "confirmation_id", "format")
enum(exports, "format", "MARKDOWN_UTF8")
check(exports, "content_size", "octet_length(content) <= 131072")
check(exports, "filename_safe", "filename !~ '[/\\\\]' AND filename <> '' AND filename NOT IN ('.','..')")
usage = table("model_usage", uid("task_id"), uid("task_run_id"), integer("call_no"), string("provider", 120), string("model", 120), col("budget_business_date", sa.Date), string("status", 16),
              big("reserved_input_tokens"), big("reserved_output_tokens"), big("input_tokens", True), big("output_tokens", True), string("usage_source", 16),
              col("reserved_cost_yuan", sa.Numeric(20, 8), True), col("actual_cost_yuan", sa.Numeric(20, 8), True), js("price_snapshot"), string("provider_request_id", nullable=True), moment("completed_at", True), mutable=True, scope="S")
scope_fk(usage, "task_id", "tasks")
scope_fk(usage, "task_run_id", "task_runs", extra=("task_id",))
unique(usage, "task_call", "task_id", "call_no")
enum(usage, "status", "RESERVED SUCCEEDED FAILED UNKNOWN")
enum(usage, "usage_source", "PROVIDER ESTIMATED UNKNOWN")
check(usage, "counts", "call_no BETWEEN 1 AND 2 AND reserved_input_tokens BETWEEN 0 AND 12000 AND reserved_output_tokens BETWEEN 0 AND 2000 AND (input_tokens IS NULL OR input_tokens >= 0) AND (output_tokens IS NULL OR output_tokens >= 0)")
check(usage, "costs", "(reserved_cost_yuan IS NULL OR reserved_cost_yuan >= 0) AND (actual_cost_yuan IS NULL OR actual_cost_yuan >= 0)")
idx(usage, "store_budget", "tenant_id", "store_id", "budget_business_date", "status")
audit = table("audit_logs", uid("tenant_id", True), uid("store_id", True), uid("source_scope_id", True), string("actor_type", 16), uid("actor_user_id", True),
              string("action", 64), string("target_type", 64), string("target_id", nullable=True), uid("request_id"), big("before_version", True), big("after_version", True), js("details"))
fk(audit, "store", ["tenant_id", "store_id"], "stores", ["tenant_id", "id"])
fk(audit, "source", ["tenant_id", "store_id", "source_scope_id"], "source_scopes", ["tenant_id", "store_id", "id"])
fk(audit, "actor", ["actor_user_id"], "users", ["id"])
enum(audit, "actor_type", "OWNER ADMIN AGENT SYSTEM ANONYMOUS")
check(audit, "scope", "(tenant_id IS NULL AND store_id IS NULL AND source_scope_id IS NULL) OR (tenant_id IS NOT NULL AND store_id IS NOT NULL)")
check(audit, "actor", "actor_type NOT IN ('OWNER','ADMIN') OR actor_user_id IS NOT NULL")
idx(audit, "store_created", "tenant_id", "store_id", "created_at DESC")
idx(audit, "request", "request_id")
keys = table("idempotency_keys", string("subject_key", 160), string("route_key", 240), hashcol("key_hash"), hashcol("request_hash"), string("state", 16),
             string("resource_type", 64, True), uid("resource_id", True), integer("response_status", True), js("response_snapshot", True), moment("expires_at"), scope="T")
unique(keys, "request_key", "tenant_id", "store_id", "subject_key", "route_key", "key_hash")
enum(keys, "state", "IN_PROGRESS COMPLETED")
check(keys, "completed", "state<>'COMPLETED' OR (resource_type IS NOT NULL AND resource_id IS NOT NULL AND response_status IS NOT NULL AND response_snapshot IS NOT NULL)")
check(keys, "expiry", "expires_at > created_at")
idx(keys, "expires", "expires_at")
schedules = table("report_schedules", string("schedule_type", 32), string("timezone", 64), col("local_time", sa.Time, server="'08:30:00'"), col("enabled", sa.Boolean, default=True, server="true"), moment("last_evaluated_at", True), mutable=True, scope="T")
unique(schedules, "store_type", "tenant_id", "store_id", "schedule_type")
enum(schedules, "schedule_type", "DAILY_REPORT")
enum(schedules, "timezone", "Asia/Shanghai")
schedule_runs = table("schedule_runs", uid("schedule_id"), uid("connection_id"), col("business_date", sa.Date), string("schedule_type", 32), big("mode_version"), big("binding_version"), uid("task_id"), string("state", 16), moment("planned_at"), moment("actual_enqueued_at"), mutable=True, scope="S")
scope_fk(schedule_runs, "schedule_id", "report_schedules", source=False)
scope_fk(schedule_runs, "task_id", "tasks")
scope_fk(schedule_runs, "connection_id", "platform_connections", source=False)
fk(schedule_runs, "source_connection", ["tenant_id", "store_id", "connection_id", "source_scope_id"], "source_scopes", ["tenant_id", "store_id", "connection_id", "id"])
unique(schedule_runs, "connection_date_type", "tenant_id", "store_id", "connection_id", "business_date", "schedule_type")
enum(schedule_runs, "schedule_type", "DAILY_REPORT")
enum(schedule_runs, "state", "QUEUED RUNNING DELIVERED FAILED")
check(schedule_runs, "versions", "mode_version > 0 AND binding_version > 0")
notifications = table("notifications", uid("schedule_run_id", True), uid("recipient_membership_id"), string("notification_type", 32), uid("report_id", True), uid("task_id"), string("dedupe_key", 240), string("title", 160), moment("read_at", True), mutable=True, scope="S")
scope_fk(notifications, "schedule_run_id", "schedule_runs")
scope_fk(notifications, "recipient_membership_id", "memberships", source=False)
scope_fk(notifications, "report_id", "daily_reports")
scope_fk(notifications, "task_id", "tasks")
unique(notifications, "recipient_dedupe", "tenant_id", "store_id", "recipient_membership_id", "dedupe_key")
enum(notifications, "notification_type", "DAILY_REPORT_READY DAILY_REPORT_FAILED")
check(notifications, "ready_report", "notification_type<>'DAILY_REPORT_READY' OR report_id IS NOT NULL")
idx(notifications, "recipient_unread", "recipient_membership_id", "read_at", "created_at DESC")
