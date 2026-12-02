"""Short transactions around every attempted tool call and committed page."""
from uuid import uuid4

from sqlalchemy import select

from ..douyin import HttpTransport
from ..douyin.normalize import (normalize_after_sale, normalize_order,
                                normalize_product, normalize_verification)
from ..models import PlatformProduct, SourceScope, ToolInvocation
from ..services.common import fail, scope_values
from ..services.sync import actor_for_task, guarded, persist_endpoint


class ObservationWriter:
    def __init__(self, session_factory, lease, batch_id, business_date, as_of, *, platform="DOUYIN_LIFE"):
        self.sessions, self.lease, self.batch_id = session_factory, lease, batch_id
        self.business_date, self.as_of = business_date, as_of
        self.platform = platform

    def call_start(self, evidence):
        with self.sessions.begin() as session:
            task = guarded(session, self.lease)
            if task.tool_calls_used >= task.tool_call_limit:
                fail("TOOL_BUDGET_EXCEEDED", "已达到本任务的工具调用上限")
            task.tool_calls_used += 1
            actor = actor_for_task(session, task)
            row = ToolInvocation(id=uuid4(), **scope_values(actor,task.source_scope_id),
                                 task_id=task.id,task_run_id=self.lease.run_id,
                                 call_seq=task.tool_calls_used,attempt_no=evidence.get("attempt_no",1),
                                 tool_name=("douyin" if self.platform == "DOUYIN_LIFE" else self.platform.lower())+"."+evidence["endpoint"],
                                 input_summary={k:evidence[k] for k in ("endpoint","method","path","query")},
                                 output_summary={"completion":"UNKNOWN","reason":"调用已预留，尚未收到完成结果"},
                                 status="TIMED_OUT",duration_ms=0)
            session.add(row)
            session.flush()
            return row.id

    def call_end(self, evidence, invocation_id):
        with self.sessions.begin() as session:
            guarded(session,self.lease)
            row = session.get(ToolInvocation,invocation_id)
            if row.task_id != self.lease.task_id or row.task_run_id != self.lease.run_id:
                raise RuntimeError("工具调用记录与执行租约不匹配")
            row.status = "SUCCEEDED" if evidence["success"] else "FAILED"
            row.duration_ms = max(0,int(evidence.get("duration_ms",0)))
            row.http_status = evidence.get("http_status")
            row.provider_error_code = str(evidence["error_code"])[:128] if evidence.get("error_code") is not None else None
            row.platform_logid = str(evidence["logid"])[:128] if evidence.get("logid") else None
            row.output_summary = {k:evidence[k] for k in ("success","http_status","error_class","error_code","logid") if k in evidence}

    def page(self, *, endpoint, query, raw_batch, evidence_ref, page_count, terminal, next_query):
        with self.sessions.begin() as session:
            task = guarded(session,self.lease)
            if endpoint == "shops":
                task.checkpoint = {**task.checkpoint,"scope_checked":True}
                return
            source = session.get(SourceScope,task.source_scope_id)
            name = "after_sales" if endpoint == "refunds" else endpoint
            if endpoint == "products":
                records = [normalize_product(r,evidence_ref) for r in raw_batch]
            elif endpoint == "orders":
                supported = set(session.scalars(select(PlatformProduct.platform_product_id).where(
                    PlatformProduct.source_scope_id==source.id,PlatformProduct.support_status!="UNSUPPORTED")))
                records = [normalize_order(r,evidence_ref,source.order_account_id,supported) for r in raw_batch]
            elif endpoint == "verifications":
                records = [normalize_verification(r,evidence_ref,source.order_account_id,source.bound_poi_id) for r in raw_batch]
            else:
                verified = source.provider_environment=="LOCAL_MOCK" or getattr(HttpTransport,"refund_date_filter_verified",False)
                records = [normalize_after_sale(r,evidence_ref,self.business_date,"refund_done_start_time" in query,verified) for r in raw_batch]
            snapshot = {name:records,"as_of":self.as_of.isoformat(),
                        "coverage":{name:{"quality":"PARTIAL","pages":page_count,
                                          "evidence_refs":[evidence_ref],"reason":"分页已保存，尚未确认整个端点覆盖"}}}
            persist_endpoint(session,self.lease,self.batch_id,snapshot,name,
                             page_checkpoint={"query":query,"next_query":next_query,"chain_page":page_count,
                                              "chain_terminal":terminal,"evidence_ref":evidence_ref,
                                              "task_run_id":str(self.lease.run_id)})
