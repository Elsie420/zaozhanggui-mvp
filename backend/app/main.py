from datetime import date, timedelta
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select, text

from .config import get_settings
from .db import SessionLocal
from .identity import COOKIE_NAME, authenticate, login, session_token
from .models import (AuthSession, DailyReport, DraftExport, Notification, PackageDraft, SourceScope,
                     PlatformProduct, TaskEvent, TaskRow, WorkerHeartbeat)
from .runtime.queue import TERMINAL, enqueue, task_json
from .security import digest
from .services import connections, packages, reports as report_service
from .services.common import active_source_ids, audit, fail, idempotent, now, scoped, source_for
from .platforms.registry import PLATFORMS
from .services.sync import report_json
from .web_schemas import (ConfirmDraft, Demo, EditDraft, ExportDraft, Login, Mode,
                          PackageInputPayload, Registration, Sync)
from .media.routes import admin_router as media_admin_router, router as media_router
from .media.body_limit import BodyLimit
from .chat.router import router as chat_router
from .merchant_ai.routes import router as merchant_ai_router
from .customer_service.routes import router as customer_service_router
from .costing.routes import router as costing_router
from .analytics.routes import router as analytics_router


def create_app(repository=None, *, session_factory=None, settings=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.settings.validate_runtime()
        yield
    application=FastAPI(title="灶掌柜",version="0.2.0",docs_url=None,redoc_url=None,lifespan=lifespan)
    application.state.settings=settings or get_settings()
    factory=session_factory or SessionLocal
    application.state.session_factory=factory
    application.add_middleware(BodyLimit)
    application.include_router(media_router)
    application.include_router(media_admin_router)
    application.include_router(chat_router)
    application.include_router(merchant_ai_router)
    application.include_router(customer_service_router)
    application.include_router(costing_router)
    application.include_router(analytics_router)

    @application.middleware("http")
    async def security_headers(request,call_next):
        body_limit=209715200 if request.url.path=="/api/v1/media/assets" and request.method=="POST" else 131072
        if request.headers.get("content-length", "").isdigit() and int(request.headers["content-length"])>body_limit:
            return JSONResponse(status_code=413,content={"detail":{"code":"BODY_TOO_LARGE","message":"请求内容过大"}})
        response=await call_next(request)
        response.headers["X-Content-Type-Options"]="nosniff"
        if "x-frame-options" in response.headers:
            del response.headers["x-frame-options"]
        response.headers["Content-Security-Policy"]=("frame-ancestors 'self' "
            "https://modelscope.cn https://*.modelscope.cn https://*.ms.show")
        response.headers["Referrer-Policy"]="same-origin"
        if request.url.path.startswith("/api/"):response.headers["Cache-Control"]="no-store"
        return response

    @application.get("/health/live")
    def live():return {"status":"ok"}

    @application.get("/health/ready")
    def ready():
        try:
            with factory() as session:
                result=readiness(session)
            if result["status"] != "ok":
                return JSONResponse(status_code=503,content=result)
            return result
        except Exception:
            return JSONResponse(status_code=503,content={"status":"not_ready","database":False,"migration":False,"worker":False})

    def readiness(session):
        session.execute(text("SELECT 1"))
        revision=session.scalar(text("SELECT version_num FROM alembic_version"))
        worker=session.scalar(select(WorkerHeartbeat.id).where(WorkerHeartbeat.status=="RUNNING",WorkerHeartbeat.deployment_version=="mvp-2026-11-17",WorkerHeartbeat.heartbeat_at>now()-timedelta(seconds=45)).limit(1))
        migration=revision=="0012_business_analytics"
        worker_ready=bool(worker)
        return {"status":"ok" if migration and worker_ready else "not_ready",
                "database":True,"migration":migration,"worker":worker_ready}

    @application.post("/api/v1/auth/login")
    def sign_in(payload:Login,request:Request,response:Response):
        with factory.begin() as session:return login(request,session,payload.login_name,payload.password,response)

    @application.get("/api/v1/auth/me")
    def me(request:Request):
        with factory() as session:return authenticate(request,session,mode="ANY")[1]

    @application.post("/api/v1/auth/logout",status_code=204)
    def sign_out(request:Request,response:Response):
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True,mode="ANY")
            token,_via=session_token(request)
            row=session.scalar(select(AuthSession).where(AuthSession.token_hash==digest(token))) if token else None
            if row is not None:row.revoked_at=now()
            audit(session,actor,"LOGOUT","user",actor.user_id)
            response.delete_cookie(COOKIE_NAME,path="/")

    @application.get("/api/v1/admin/status")
    def admin_status(request:Request):
        with factory() as session:
            _,identity=authenticate(request,session,mode="ADMIN")
            try:
                status=readiness(session)
            except Exception:
                status={"status":"not_ready","database":False,"migration":False,"worker":False}
            return {**status,"demo_only":identity["demo_only"]}

    @application.get("/api/v1/connection")
    def connection(request:Request,platform:str="DOUYIN_LIFE"):
        with factory() as session:
            actor,_=authenticate(request,session)
            return connections.connection_json(session,actor,application.state.settings,platform=platform)

    @application.get("/api/v1/connections")
    def all_connections(request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            return [connections.connection_json(session,actor,application.state.settings,platform=p) for p in PLATFORMS]

    @application.put("/api/v1/connection/registration")
    def registration(payload:Registration,request:Request,platform:str="DOUYIN_LIFE"):
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True)
            return connections.register(session,actor,application.state.settings,payload.model_dump(),platform=platform)

    def task_action(request,payload,route,operation):
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True)
            def perform():
                result=operation(session,actor)
                return result,"task",UUID(result["task_id"]),202
            return idempotent(session,actor,request.headers.get("idempotency-key"),route,payload,perform)

    @application.post("/api/v1/connection/demo",status_code=202)
    def demo(payload:Demo,request:Request,platform:str="DOUYIN_LIFE"):
        data=payload.model_dump()
        return task_action(request,{**data,"platform":platform},"connection/demo",lambda s,a:connections.start_demo(s,a,application.state.settings,data,platform=platform))

    @application.post("/api/v1/connection/mode",status_code=202)
    def mode(payload:Mode,request:Request,platform:str="DOUYIN_LIFE"):
        data=payload.model_dump(mode="json")
        return task_action(request,{**data,"platform":platform},"connection/mode",lambda s,a:connections.switch_mode(s,a,application.state.settings,data,platform=platform))

    @application.post("/api/v1/connection/check",status_code=202)
    def check(request:Request,platform:str="DOUYIN_LIFE"):
        return task_action(request,{"platform":platform},"connection/check",lambda s,a:connections.check_connection(s,a,application.state.settings,platform=platform))

    @application.post("/api/v1/reports/sync",status_code=202)
    def synchronize(payload:Sync,request:Request,platform:str="DOUYIN_LIFE"):
        data=payload.model_dump(exclude_none=True)
        if payload.business_date:
            try:date.fromisoformat(payload.business_date)
            except ValueError:fail("DATE_INVALID","请填写有效业务日期",422)
        def operation(session,actor):
            conn,source=source_for(session,actor,lock=True,platform=platform)
            return task_json(enqueue(session,actor,conn,source,"sync_store",data))
        return task_action(request,{**data,"platform":platform},"reports/sync",operation)

    def report_rows(session,actor):
        _,source=source_for(session,actor)
        return scoped(DailyReport,actor).where(DailyReport.source_scope_id==source.id).order_by(DailyReport.business_date.desc(),DailyReport.revision.desc())

    @application.get("/api/v1/reports/latest")
    def latest_report(request:Request,platform:str="DOUYIN_LIFE",mode:str|None=None):
        with factory() as session:
            actor,_=authenticate(request,session)
            rows=report_service.list_reports(session,actor,platform=platform,mode=mode)
            return rows[0] if rows else None

    @application.get("/api/v1/reports")
    def reports(request:Request,platform:str="DOUYIN_LIFE",mode:str|None=None):
        with factory() as session:
            actor,_=authenticate(request,session)
            return report_service.list_reports(session,actor,platform=platform,mode=mode)

    @application.get("/api/v1/reports/{report_id}/evidence")
    def evidence(report_id:UUID,request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            sources=active_source_ids(session,actor)
            row=session.scalar(scoped(DailyReport,actor).where(DailyReport.id==report_id,DailyReport.source_scope_id.in_(sources)))
            if not row:fail("REPORT_NOT_FOUND","当前数据源没有该日报",404)
            return row.evidence

    @application.get("/api/v1/products")
    def products(request:Request,platform:str="DOUYIN_LIFE",mode:str|None=None):
        with factory() as session:
            actor,_=authenticate(request,session)
            sources=active_source_ids(session,actor,platform=platform,mode=mode or ("MOCK" if platform=="ALL" else None))
            return [packages.product_json(session,p) for p in session.scalars(scoped(PlatformProduct,actor).where(PlatformProduct.source_scope_id.in_(sources),PlatformProduct.visible.is_(True)).order_by(PlatformProduct.platform_product_id))]

    @application.put("/api/v1/products/{product_id}/input")
    def product_input(product_id:UUID,payload:PackageInputPayload,request:Request):
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True)
            return packages.save_input(session,actor,packages.product_for(session,actor,product_id,lock=True),payload.model_dump())

    @application.post("/api/v1/products/{product_id}/propose",status_code=202)
    def proposal(product_id:UUID,request:Request):
        def operation(session,actor):
            product=packages.product_for(session,actor,product_id)
            product_source=session.get(SourceScope,product.source_scope_id)
            conn,source=source_for(session,actor,lock=True,platform=product_source.platform)
            packages.require_single_sku(session,product)
            return task_json(enqueue(session,actor,conn,source,"propose_package",{"product_id":str(product_id)}))
        return task_action(request,{"product_id":str(product_id)},"products/propose",operation)

    @application.get("/api/v1/drafts")
    def drafts(request:Request,platform:str="DOUYIN_LIFE",mode:str|None=None):
        with factory() as session:
            actor,_=authenticate(request,session)
            sources=active_source_ids(session,actor,platform=platform,mode=mode or ("MOCK" if platform=="ALL" else None))
            return [packages.draft_json(session,d) for d in session.scalars(scoped(PackageDraft,actor).where(PackageDraft.source_scope_id.in_(sources)).order_by(PackageDraft.created_at.desc()).limit(100))]

    @application.get("/api/v1/drafts/{draft_id}")
    def draft(draft_id:UUID,request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            return packages.draft_json(session,packages.draft_for(session,actor,draft_id))

    @application.put("/api/v1/drafts/{draft_id}")
    def edit_draft(draft_id:UUID,payload:EditDraft,request:Request):
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True)
            return packages.edit(session,actor,packages.draft_for(session,actor,draft_id,lock=True),payload.model_dump())

    def draft_action(draft_id,payload,request,export=False):
        data=payload.model_dump()
        with factory.begin() as session:
            actor,_=authenticate(request,session,write=True)
            def operation():
                draft=packages.draft_for(session,actor,draft_id,lock=True)
                result=packages.export(session,actor,draft,data) if export else packages.confirm(session,actor,draft,data)
                return result,"export" if export else "draft",UUID(result["id"]),200
            return idempotent(session,actor,request.headers.get("idempotency-key"),f"drafts/{draft_id}/"+("exports" if export else "confirm"),data,operation)

    @application.post("/api/v1/drafts/{draft_id}/confirm")
    def confirm_draft(draft_id:UUID,payload:ConfirmDraft,request:Request):return draft_action(draft_id,payload,request)

    @application.post("/api/v1/drafts/{draft_id}/exports")
    def export_draft(draft_id:UUID,payload:ExportDraft,request:Request):return draft_action(draft_id,payload,request,True)

    @application.get("/api/v1/exports/{export_id}/download")
    def download(export_id:UUID,request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            row=session.scalar(scoped(DraftExport,actor).where(DraftExport.id==export_id))
            if not row:fail("EXPORT_NOT_FOUND","没有该导出文件",404)
            return Response(row.content,media_type="text/markdown; charset=utf-8",headers={"Content-Disposition":f'attachment; filename="{row.filename}"'})

    def owned_task(session,actor,task_id):
        task=session.scalar(scoped(TaskRow,actor).where(TaskRow.id==task_id,TaskRow.task_type!="legacy_echo"))
        if not task:fail("TASK_NOT_FOUND","没有该任务",404)
        return task

    @application.get("/api/v1/tasks/{task_id}")
    def task(task_id:UUID,request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            return task_json(owned_task(session,actor,task_id))

    @application.get("/api/v1/tasks/{task_id}/events")
    def events(task_id:UUID,request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            task=owned_task(session,actor,task_id)
            rows=session.scalars(scoped(TaskEvent,actor).where(TaskEvent.task_id==task_id).order_by(TaskEvent.event_seq).limit(200))
            return {"events":[{"id":row.event_seq,"event_type":row.event_type,"message":row.payload.get("message",""),"created_at":row.created_at.isoformat()} for row in rows],"terminal":task.status in TERMINAL}

    @application.get("/api/v1/notifications")
    def notifications(request:Request):
        with factory() as session:
            actor,_=authenticate(request,session)
            rows=session.scalars(scoped(Notification,actor).where(Notification.recipient_membership_id==actor.membership_id).order_by(Notification.created_at.desc()).limit(50))
            return [{"id":str(n.id),"title":n.title,"read_at":str(n.read_at) if n.read_at else None,"created_at":n.created_at.isoformat()} for n in rows]

    static=Path(application.state.settings.static_files_dir) if application.state.settings.static_files_dir else None
    if static and (static/"index.html").is_file():
        @application.get("/{path:path}",include_in_schema=False)
        def spa(path:str):
            if path=="api" or path.startswith(("api/","health/")):fail("NOT_FOUND","接口不存在",404)
            candidate=(static/path).resolve()
            if not candidate.is_relative_to(static.resolve()):fail("NOT_FOUND","文件不存在",404)
            if candidate.is_file():return FileResponse(candidate)
            if path.startswith("assets/"):fail("NOT_FOUND","文件不存在",404)
            return FileResponse(static/"index.html")
    return application

app=create_app()
