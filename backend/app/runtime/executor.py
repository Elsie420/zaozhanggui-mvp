from datetime import date, datetime, timedelta, timezone
import logging
import threading

from fastapi import HTTPException
from sqlalchemy import select

from ..douyin import DouyinConnector, HttpTransport, MockTransport, fixture_context
from ..models import ConnectionCheck, PlatformConnection, PlatformProduct, SourceScope, TaskRow
from ..services.common import now, scope_values
from ..services.connections import live_blockers
from ..services.packages import propose
from ..services.sync import (actor_for_task, begin_batch, complete_sync, guarded,
                             persist_endpoint)
from .queue import LostLease, claim, fenced, finish, register_worker, renew
from .observations import ObservationWriter
from ..platforms.registry import context_for, mock_adapter

log=logging.getLogger(__name__)


def execute(session_factory,settings,lease):
    with session_factory() as session:
        task=session.get(TaskRow,lease.task_id)
        task_type,payload=task.task_type,dict(task.input_snapshot)
        source=session.get(SourceScope,task.source_scope_id) if task.source_scope_id else None
        if source:
            platform=source.platform
            environment,scenario=source.provider_environment,source.scenario
            account,poi=source.order_account_id,source.bound_poi_id
            fixed_date=source.fixture_business_date
        else: environment=scenario=account=poi=fixed_date=None
    if task_type=="agent_turn":
        from ..chat.runner import execute_agent
        execute_agent(session_factory, settings, lease)
        return
    if task_type not in {"check_connection", "propose_package", "sync_store", "build_daily_report"}:
        raise RuntimeError(f"Unsupported task type: {task_type}")
    if task_type=="check_connection":
        with session_factory.begin() as session:
            task=fenced(session,lease)
            actor=actor_for_task(session,task)
            connection=session.get(PlatformConnection,task.connection_id)
            blockers=live_blockers(session,actor,connection,settings)
            completed=now()
            row=ConnectionCheck(**scope_values(actor),connection_id=connection.id,task_id=task.id,binding_version=task.binding_version,
                                credential_version=settings.douyin_credential_version,result="NEED_AUTH" if blockers else "READY",
                                capabilities={"checks":[{"message":m,"passed":False} for m in blockers]},candidate_pois=[],account_scope={},
                                completed_at=completed,expires_at=completed+timedelta(minutes=5))
            session.add(row);session.flush()
            finish(session,lease,"blocked" if blockers else "succeeded",{"connection_check_id":str(row.id),"live_ready":not blockers,"blockers":blockers},
                   ("LIVE_NOT_READY","；".join(blockers)[:1000]) if blockers else None)
        return
    if task_type=="propose_package":
        with session_factory.begin() as session:
            task=guarded(session,lease)
            actor=actor_for_task(session,task)
            product=session.scalar(select(PlatformProduct).where(PlatformProduct.id==payload["product_id"],PlatformProduct.source_scope_id==task.source_scope_id,
                                                                PlatformProduct.tenant_id==task.tenant_id,PlatformProduct.store_id==task.store_id).with_for_update())
            if not product: raise RuntimeError("任务引用的商品不在锁定数据源")
            result=propose(session,actor,product,task)
            finish(session,lease,"succeeded",result)
        return
    context=context_for(platform)
    business_date=date.fromisoformat(payload.get("business_date") or str(fixed_date or (now().astimezone(timezone(timedelta(hours=8))).date()-timedelta(days=1))))
    as_of=datetime.fromisoformat(payload.get("as_of") or context["as_of"]) if environment=="LOCAL_MOCK" else now()
    with session_factory.begin() as session:
        batch_id=begin_batch(session,lease,business_date,as_of)
        task=fenced(session,lease)
        remaining=max(1,(task.deadline_at-now()).total_seconds())
        call_budget=task.tool_call_limit-task.tool_calls_used
    writer = ObservationWriter(session_factory,lease,batch_id,business_date,as_of,platform=platform)
    if environment=="LOCAL_MOCK":
        connector=mock_adapter(platform,scenario,settings,max_requests=call_budget,deadline_seconds=remaining,writer=writer)
    else:
        # No path silently falls back to Mock when a real source is unavailable.
        if platform != "DOUYIN_LIFE" or not HttpTransport.live_ready:
            raise RuntimeError("真实连接器尚未通过官方环境验收")
        transport=HttpTransport(settings.douyin_client_key.get_secret_value(),settings.douyin_client_secret.get_secret_value())
        connector=DouyinConnector(transport,deadline_seconds=remaining,max_requests=call_budget,
                                  on_page=writer.page,on_call_start=writer.call_start,on_call_end=writer.call_end)
    snapshot=connector.fetch_snapshot(account,poi,business_date,as_of)
    for endpoint in ("products","orders","verifications","after_sales"):
        with session_factory.begin() as session:
            persist_endpoint(session,lease,batch_id,snapshot,endpoint)
    with session_factory.begin() as session:
        status,result,error=complete_sync(session,lease,batch_id,snapshot,settings)
        finish(session,lease,status,result,error)


def process_one(session_factory,settings,worker_id=None,task_id=None,*,raise_errors=False):
    with session_factory.begin() as session:
        worker_id=worker_id or register_worker(session)
        lease=claim(session,worker_id,task_id)
    if not lease: return False
    stopped=threading.Event()
    def heartbeat():
        while not stopped.wait(15):
            try:
                with session_factory.begin() as session: renew(session,lease)
            except LostLease: return
            except Exception:
                log.error("Worker heartbeat failed for task %s",lease.task_id)
                return
    thread=threading.Thread(target=heartbeat,daemon=True)
    thread.start()
    try:
        execute(session_factory,settings,lease)
    except LostLease:
        log.info("Execution stopped after loss of lease for task %s",lease.task_id)
    except Exception as exc:
        if raise_errors:
            raise
        # Never store provider payloads, secrets, exception repr or stack traces in task JSON.
        if isinstance(exc,HTTPException) and isinstance(exc.detail,dict):
            error=(exc.detail["code"],exc.detail["message"][:1000])
        else:
            error=("EXECUTION_FAILED","任务执行失败，请检查连接或输入后重新操作")
        log.error("Task %s failed (%s)",lease.task_id,type(exc).__name__)
        try:
            with session_factory.begin() as session: finish(session,lease,"failed",error=error)
        except LostLease: pass
    finally:
        stopped.set();thread.join(timeout=1)
    return True
