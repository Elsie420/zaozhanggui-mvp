"""Persist scoped observations and report snapshots; no fixture result shortcuts."""
from datetime import date, datetime, time, timedelta, timezone
from copy import deepcopy
from decimal import Decimal
import json
from uuid import uuid4

from sqlalchemy import func, null, select

from ..douyin import CONTRACT_VERSION
from ..models import (AfterSaleOrder, CostVersion, DailyReport, Membership, OrderItem,
                      PlatformCertificate, PlatformConnection, PlatformOrder, PlatformProduct,
                      RefundItem, SourceScope, SyncBatch, SyncPartition, TaskRow, VerificationRecord)
from ..rules import calculate_daily
from ..runtime.queue import event, fenced
from .common import Actor, content_hash, now, scope_values
from .packages import latest_input, save_input

SHANGHAI = timezone(timedelta(hours=8))


def timestamp(value):
    return datetime.fromisoformat(value) if isinstance(value, str) and value else value


def actor_for_task(session, task):
    query = select(Membership).where(Membership.tenant_id == task.tenant_id, Membership.store_id == task.store_id,
                                     Membership.role == "OWNER", Membership.status == "ACTIVE")
    if task.trigger not in {"schedule", "backfill"} or task.requested_by is not None:
        query = query.where(Membership.user_id == task.requested_by)
    member = session.scalar(query.order_by(Membership.created_at).limit(1))
    if not member:
        raise RuntimeError("任务请求者已失去业务权限")
    return Actor(member.user_id, member.tenant_id, member.store_id, member.id, "老板")


def guarded(session, lease):
    task = session.get(TaskRow, lease.task_id)
    if task.source_scope_id:
        session.scalar(select(SourceScope).where(SourceScope.id == task.source_scope_id).with_for_update())
    return fenced(session, lease)


def begin_batch(session, lease, business_date, as_of):
    task = guarded(session, lease)
    batch = session.scalar(select(SyncBatch).where(SyncBatch.task_id == task.id))
    if not batch:
        start = datetime.combine(business_date, time.min, SHANGHAI)
        batch = SyncBatch(id=uuid4(), tenant_id=task.tenant_id, store_id=task.store_id, source_scope_id=task.source_scope_id,
                          task_id=task.id, binding_version=task.binding_version, requested_from=start,
                          requested_to=as_of, status="RUNNING", contract_version=task.contract_version, coverage={}, started_at=now())
        session.add(batch); session.flush()
    batch.status = "RUNNING"
    return batch.id


def common_fact(actor, source, batch, record, observed):
    # Preserve only normalized whitelist fields. Never retain buyers, addresses or redeemable codes.
    raw = {k:v for k,v in record.items() if k != "raw"}
    return {**scope_values(actor, source.id), "last_seen_batch_id":batch.id, "platform_updated_at":timestamp(record.get("platform_updated_at")),
            "observed_at":observed, "raw_minimal":raw, "raw_expires_at":now()+timedelta(days=7),
            "quality_issues":record.get("issues",[]),
            "normalized_hash":content_hash({k:v for k,v in raw.items() if k != "evidence_refs"})}


def upsert(session, cls, source, identity_name, identity, values):
    if not identity:
        return None, False
    row = session.scalar(select(cls).where(cls.source_scope_id == source.id, getattr(cls,identity_name) == identity))
    if row:
        incoming, stored = values.get("platform_updated_at"), row.platform_updated_at
        if stored and incoming and incoming < stored:
            return row, False
        if stored and incoming and incoming == stored and row.normalized_hash != values["normalized_hash"]:
            row.quality_issues = list(set(row.quality_issues+["conflicting_platform_version"]))
            return row, False
        if cls is PlatformOrder:
            # A later refund/status response cannot erase previously proven payment.
            for field in ("paid_at", "paid_amount_fen"):
                if values.get(field) is None and getattr(row, field) is not None:
                    values[field] = getattr(row, field)
                    raw_value = values[field].isoformat() if isinstance(values[field], datetime) else values[field]
                    values["raw_minimal"] = {**values["raw_minimal"], field: raw_value}
            values["normalized_hash"] = content_hash({k:v for k,v in values["raw_minimal"].items() if k != "evidence_refs"})
        for key,value in values.items():
            setattr(row,key,value)
    else:
        row = cls(id=uuid4(), **{identity_name:identity}, **values)
        session.add(row)
    session.flush()
    return row, True


def persist_endpoint(session, lease, batch_id, snapshot, endpoint, *, page_checkpoint=None):
    task = guarded(session, lease)
    actor = actor_for_task(session, task)
    source, batch = session.get(SourceScope,task.source_scope_id), session.get(SyncBatch,batch_id)
    coverage = deepcopy(snapshot["coverage"][endpoint])
    observed = timestamp(snapshot["as_of"])
    records = snapshot[endpoint]
    product_map = {p.platform_product_id:p for p in session.scalars(select(PlatformProduct).where(PlatformProduct.source_scope_id==source.id))}
    order_map = {o.platform_order_id:o for o in session.scalars(select(PlatformOrder).where(PlatformOrder.source_scope_id==source.id))}
    certificate_map = {c.platform_certificate_id:c for c in session.scalars(select(PlatformCertificate).where(PlatformCertificate.source_scope_id==source.id))}
    canonical_overrides = 0
    for r in records:
        base = common_fact(actor,source,batch,r,observed)
        if endpoint == "products":
            support = r.get("support_status", "UNSUPPORTED") if source.platform == "DOUYIN_LIFE" else "UNSUPPORTED"
            values = dict(base,platform_sku_id=r.get("platform_sku_id") if source.platform == "DOUYIN_LIFE" else None,
                          name=r.get("name") or r.get("title") or "未命名商品",product_type_raw=str(r.get("product_type_raw")),
                          status_raw=str(r.get("online_status_raw",r.get("status_raw"))),support_status={"NEEDS_INPUT":"NEEDS_MAPPING"}.get(support,support),
                          visible=True,details={"evidence_refs":r.get("evidence_refs",[]),"sku_source":"PRODUCT" if r.get("platform_sku_id") and source.platform == "DOUYIN_LIFE" else None,
                                                "pricing_block_reason":r.get("pricing_block_reason"),"price_fen":r.get("price_fen"),"menu":r.get("menu",[])})
            p,accepted=upsert(session,PlatformProduct,source,"platform_product_id",r["platform_product_id"],values)
            if p: product_map[p.platform_product_id]=p
            if p and not accepted: canonical_overrides += 1
        elif endpoint == "orders":
            values=dict(base,merchant_account_id=r.get("platform_account_id") or source.order_account_id,status_raw=str(r.get("status_raw")),order_type_raw=str(r.get("order_type_raw")),
                        ordered_at=timestamp(r.get("created_at_platform")),paid_at=timestamp(r.get("paid_at")),paid_amount_fen=r.get("paid_amount_fen"),quantity=r.get("quantity"),
                        payment_fact_quality="PARTIAL" if r.get("issues") else "COMPLETE")
            order,accepted=upsert(session,PlatformOrder,source,"platform_order_id",r["platform_order_id"],values)
            if not order: continue
            if not accepted:
                canonical_overrides += 1
                continue
            order_map[order.platform_order_id]=order
            grouped={}
            for item in r.get("products",[]):
                if not item.get("platform_product_id") or not isinstance(item.get("quantity"),int) or item["quantity"]<=0: continue
                key=content_hash([item["platform_product_id"],item.get("platform_sku_id")])
                if key in grouped: grouped[key]["quantity"]+=item["quantity"]
                else: grouped[key]=dict(item)
            for key,item in grouped.items():
                product=product_map.get(item["platform_product_id"])
                existing=session.scalar(select(OrderItem).where(OrderItem.order_id==order.id,OrderItem.item_key==key))
                vals=dict(base,order_id=order.id,item_key=key,platform_product_id=item["platform_product_id"],platform_sku_id=item.get("platform_sku_id"),
                          product_id=product.id if product else None,name_snapshot=item.get("name"),quantity=item["quantity"])
                if existing:
                    for k,v in vals.items(): setattr(existing,k,v)
                else: session.add(OrderItem(id=uuid4(),**vals))
            session.flush()
            for certificate in r.get("certificates",[]):
                c,_=upsert(session,PlatformCertificate,source,"platform_certificate_id",certificate.get("platform_certificate_id"),
                         dict(base,order_id=order.id,platform_order_item_id=None,order_item_id=None,item_status_raw=str(certificate.get("status_raw")),item_updated_at=None))
                if c: certificate_map[c.platform_certificate_id]=c
        elif endpoint == "verifications":
            certificate=certificate_map.get(r.get("platform_certificate_id"))
            _,accepted=upsert(session,VerificationRecord,source,"platform_verify_id",r.get("platform_verify_id"),
                   dict(base,platform_certificate_id=r.get("platform_certificate_id"),certificate_id=certificate.id if certificate else None,
                        verified_poi_id=r.get("platform_poi_id") or source.bound_poi_id,verified_at=timestamp(r.get("verified_at")),amount_fen=r.get("amount_fen"),
                        status_raw=str(r.get("status_raw")),effective_status={"VERIFIED":"EFFECTIVE","CANCELED":"CANCELLED"}.get(r.get("effective_status"),"UNKNOWN")))
            if not accepted: canonical_overrides += 1
        else:
            order=order_map.get(r.get("platform_order_id"))
            after_sale,accepted=upsert(session,AfterSaleOrder,source,"platform_after_sale_id",r.get("platform_after_sale_id"),
                              dict(base,platform_order_id=r.get("platform_order_id"),order_id=order.id if order else None,status_raw=str(r.get("status_raw")),
                                   normalized_status={"CLOSED":"FAILED","UNSUPPORTED":"UNKNOWN"}.get(r["normalized_status"],r["normalized_status"]),
                                   completed_business_date=date.fromisoformat(r["completed_business_date"]) if r.get("completed_business_date") else None,
                                   completed_date_evidence={"date_filter_verified":coverage.get("date_filter_verified",False),"basis":r.get("date_basis"),"contract_version":source.contract_version},
                                   date_membership_quality="COMPLETE" if r.get("date_filter_verified") else "UNAVAILABLE",amount_raw=null()))
            if not accepted: canonical_overrides += 1
            if after_sale and accepted:
                for refund in r.get("refund_items",[]):
                    upsert(session,RefundItem,source,"platform_refund_id",refund.get("platform_refund_id"),dict(base,after_sale_id=after_sale.id,status_raw=str(refund.get("status_raw")),amount_raw=null(),time_raw=null()))
    if canonical_overrides:
        coverage.update(quality="PARTIAL", canonical_overrides=canonical_overrides,
                        reason="部分观察早于已保存的平台版本或存在版本冲突，已保留已验证事实")
    if endpoint=="products" and coverage["quality"]=="COMPLETE":
        ids={r["platform_product_id"] for r in records}
        for product in product_map.values():
            if product.platform_product_id not in ids: product.visible=False
    name={"products":"PRODUCTS","orders":"ORDERS","verifications":"VERIFICATIONS","after_sales":"AFTER_SALES"}[endpoint]
    partition=session.scalar(select(SyncPartition).where(SyncPartition.batch_id==batch.id,SyncPartition.endpoint==name))
    if not partition:
        partition=SyncPartition(id=uuid4(),**scope_values(actor,source.id),batch_id=batch.id,endpoint=name,
                                query_basis={"products":"SNAPSHOT","orders":"UPDATED_AT","verifications":"VERIFIED_AT","after_sales":"REFUND_COMPLETED_AT"}[endpoint],
                                window_start=batch.requested_from,window_end=batch.requested_to,status="QUEUED",checkpoint={})
        session.add(partition)
    previous = partition.checkpoint or {}
    partition.status={"COMPLETE":"COMPLETE","PARTIAL":"PARTIAL","UNAVAILABLE":"PARTIAL" if partition.pages_committed else "FAILED"}[coverage["quality"]]
    partition.checkpoint={**previous,"endpoint_complete":coverage["quality"]=="COMPLETE",
                          "recovery":"replay_read_endpoint_with_scoped_upsert","evidence_refs":coverage.get("evidence_refs",[])}
    if page_checkpoint is not None:
        partition.checkpoint = {**partition.checkpoint,"last_committed_page":page_checkpoint}
        partition.rows_seen = (partition.rows_seen or 0) + len(records)
        partition.rows_upserted = (partition.rows_upserted or 0) + len(records)
        partition.pages_committed = (partition.pages_committed or 0) + 1
    elif coverage["quality"] != "UNAVAILABLE":
        partition.rows_seen=partition.rows_upserted=len(records)
        partition.pages_committed=max(partition.pages_committed or 0,coverage.get("pages",0))
    partition.successful_watermark=batch.requested_to if coverage["quality"]=="COMPLETE" else None
    partition.lease_version,partition.task_run_id,partition.lease_expires_at=lease.version,lease.run_id,task.lease_expires_at
    partition.quality_issues=[coverage["reason"]] if coverage.get("reason") else []
    batch.coverage={**batch.coverage,endpoint:coverage}
    task.checkpoint={**task.checkpoint,"committed_endpoints":list(batch.coverage),"last_endpoint":endpoint}
    event(session,task,"SYNC_ENDPOINT",f"已处理 {endpoint}",rows=len(records),quality=coverage["quality"])
    session.flush()


def complete_sync(session,lease,batch_id,snapshot,settings):
    task=guarded(session,lease)
    actor=actor_for_task(session,task)
    source,batch=session.get(SourceScope,task.source_scope_id),session.get(SyncBatch,batch_id)
    snapshot = canonical_snapshot(session, source, batch, snapshot)
    result=calculate_daily(snapshot,date.fromisoformat(snapshot["business_date"]))
    if result["quality"]=="UNAVAILABLE":
        observed = any(
            snapshot["coverage"].get(endpoint, {}).get("quality") == "COMPLETE"
            or (snapshot["coverage"].get(endpoint, {}).get("quality") == "PARTIAL"
                and (snapshot["coverage"][endpoint].get("pages", 0) > 0 or snapshot.get(endpoint)))
            for endpoint in ("products", "orders", "verifications", "after_sales", "bills")
        )
        if not observed:
            batch.status,batch.finished_at="FAILED",now()
            return "failed",None,("ALL_DATA_UNAVAILABLE","全部必要数据获取失败，未生成零元日报")
        # A product-only platform still has a useful persisted observation. Keep
        # every unavailable metric null instead of inventing a zero-sales day.
        result["quality"] = "PARTIAL"
        result["insights"] = ["已获取部分平台数据，当前接口能力尚不足以计算经营指标，请查看来源覆盖。"]
    if task.input_snapshot.get("seed") and source.provider_environment=="LOCAL_MOCK" and source.platform=="DOUYIN_LIFE":
        merchant_path=settings.fixtures_dir/"merchant-input.json"
        merchant=json.loads(merchant_path.read_text(encoding="utf-8"))
        if source.scenario=="normal":
            for payload in merchant["packages"]:
                product=session.scalar(select(PlatformProduct).where(PlatformProduct.source_scope_id==source.id,PlatformProduct.platform_product_id==payload["product_id"]).with_for_update())
                if product and latest_input(session,product) is None:
                    save_input(session,actor,product,{"package_name":payload["package_name"],"contents":[{"name":item["name"],"quantity":item["quantity"],"unit_ingredient_cost_fen":item["ingredient_cost_fen"]} for item in payload["contents"]],
                               "packaging_cost_fen":payload["packaging_cost_fen"],"reference_price_fen":payload["reference_price_fen"],"target_margin_bps":merchant["target_food_packaging_margin_bps"],"single_sku_confirmed":payload["single_sku_confirmed"]},source_kind="EXAMPLE_OWNER_INPUT")
        if all(snapshot["coverage"][k]["quality"]=="COMPLETE" for k in ("products","orders","verifications","after_sales")):
            batch.coverage={**batch.coverage,"mock_seed":{"state":"COMPLETE","fixture_version":CONTRACT_VERSION,"scenario":source.scenario,"merchant_input_hash":content_hash(merchant),"completed_at":now().isoformat()}}
    elif task.input_snapshot.get("seed") and source.provider_environment=="LOCAL_MOCK":
        # Platform capability gaps are expected and must not cause endless seeding.
        batch.coverage={**batch.coverage,"mock_seed":{"state":"COMPLETE","fixture_version":source.contract_version,"scenario":source.scenario,"completed_at":now().isoformat()}}
    report=session.scalar(select(DailyReport).where(DailyReport.task_id==task.id))
    if report is None:
        revision=(session.scalar(select(func.max(DailyReport.revision)).where(DailyReport.source_scope_id==source.id,DailyReport.business_date==date.fromisoformat(snapshot["business_date"]))) or 0)+1
        metrics=dict(result["metrics"])
        average=metrics["average_paid_order_amount_yuan"]
        metrics["average_paid_order_amount_fen"]={**average,"value":int(Decimal(average["value"])*100) if average["value"] is not None else None}
        for name in ("refund_amount_fen","settled_income_fen","net_profit_fen"):
            metrics[name]={"value":None,"quality":"NOT_IN_SCOPE","reason":"本版未纳入该口径"}
        evidence={k:[{key:value for key,value in r.items() if key!="raw"} for r in snapshot[k]] for k in ("orders","verifications","after_sales")}
        if source.platform == "TAOBAO_SHANGOU_INSTORE":
            # Settlement observations retain their own scope; they must never
            # masquerade as payment, redemption or consumer refund facts.
            evidence["bills"] = snapshot.get("bills", [])
            batch.coverage = {**batch.coverage, "bills": snapshot["coverage"].get("bills", {})}
        evidence.update(coverage=snapshot["coverage"],batch_id=str(batch.id))
        report=DailyReport(id=uuid4(),**scope_values(actor,source.id),business_date=date.fromisoformat(snapshot["business_date"]),revision=revision,task_id=task.id,
                           metric_schema_version="2026-11-17.m1",rule_version="2026-11-17.r1",metrics=metrics,overall_quality=result["quality"],evidence=evidence,
                           data_as_of=timestamp(snapshot["as_of"]),summary_mode="TEMPLATE",summary="根据已验证字段与规则生成的经营日报。",facts=result["insights"][:3],suggestions=[])
        session.add(report);session.flush()
    all_complete = result["quality"]=="COMPLETE" and all(snapshot["coverage"].get(k,{}).get("quality")=="COMPLETE" for k in ("products","orders","verifications","after_sales"))
    batch.status="COMPLETE" if all_complete else "PARTIAL"
    batch.finished_at=now()
    connection=session.get(PlatformConnection,source.connection_id)
    if connection.active_source_scope_id==source.id:
        connection.last_successful_sync_at=now()
    return ("succeeded" if all_complete else "partial"),{"report_id":str(report.id)},None


def canonical_snapshot(session, source, batch, incoming):
    """Use only this query's identities; never claim historical whole-store coverage."""
    result = deepcopy(incoming)
    result["coverage"].update({k:v for k,v in batch.coverage.items() if k != "mock_seed"})
    for endpoint, model, identity in (("orders",PlatformOrder,"platform_order_id"),
                                     ("verifications",VerificationRecord,"platform_verify_id"),
                                     ("after_sales",AfterSaleOrder,"platform_after_sale_id")):
        canonical=[]
        for observed in incoming[endpoint]:
            row = session.scalar(select(model).where(model.source_scope_id==source.id, getattr(model,identity)==observed.get(identity))) if observed.get(identity) else None
            if row is None:
                canonical.append(observed)
                continue
            record = deepcopy(row.raw_minimal)
            record["issues"] = list(set(record.get("issues",[])+row.quality_issues))
            record["persisted_batch_id"] = str(row.last_seen_batch_id)
            canonical.append(record)
        result[endpoint] = canonical
    return result


def report_json(session,report):
    source=session.get(SourceScope,report.source_scope_id)
    return {"id":str(report.id),"platform":source.platform,"currency":"CNY","business_date":str(report.business_date),"as_of":report.data_as_of.isoformat(),
            "source_scope_id":str(report.source_scope_id),"mode":"MOCK" if source.provider_environment=="LOCAL_MOCK" else "LIVE",
            "quality":report.overall_quality,"revision":report.revision,"metrics":report.metrics,"insights":report.facts,"explanation_mode":report.summary_mode}
