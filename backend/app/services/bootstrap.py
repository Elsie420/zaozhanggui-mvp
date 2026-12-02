"""Idempotent identity and demo initialization, invoked after Alembic."""
import argparse
from datetime import time
from uuid import uuid4

from sqlalchemy import select, text

from ..models import (Membership, PlatformConnection, ReportSchedule, SourceScope,
                      Store, SyncBatch, TaskRow, Tenant, User)
from ..security import hash_password, verify_password
from .common import Actor, now, scoped
from .connections import start_demo
from ..platforms.registry import PLATFORMS, LABELS, context_for


def initialize(session_factory, settings, *, reset_mock=False):
    with session_factory.begin() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(72950421)"))
        member = session.scalar(select(Membership).where(Membership.role == "OWNER", Membership.status == "ACTIVE").order_by(Membership.created_at).limit(1))
        if member is None:
            login = (settings.bootstrap_owner_login or "").strip().lower()
            password = settings.bootstrap_owner_password.get_secret_value() if settings.bootstrap_owner_password else ""
            if not login or not password or len(login) > 120:
                raise RuntimeError("首次启动必须配置 BOOTSTRAP_OWNER_LOGIN 与 BOOTSTRAP_OWNER_PASSWORD")
            tenant = Tenant(id=uuid4(), name="演示商家" if settings.demo_only else "我的商家", status="ACTIVE")
            session.add(tenant); session.flush()
            user = session.scalar(select(User).where(User.login_name == login))
            if user is not None:
                raise RuntimeError("初始化账号已存在但无有效 Owner，不自动改写现有权限")
            user = User(id=uuid4(), login_name=login, display_name="老板", password_hash=hash_password(password),
                        system_role="NONE", status="ACTIVE", password_changed_at=now())
            store = Store(id=uuid4(), tenant_id=tenant.id, name="灶掌柜演示店" if settings.demo_only else "我的门店",
                          timezone="Asia/Shanghai", status="ACTIVE", default_target_margin_bps=4500)
            session.add_all([user, store]); session.flush()
            member = Membership(id=uuid4(), tenant_id=tenant.id, store_id=store.id, user_id=user.id, role="OWNER", status="ACTIVE")
            session.add(member); session.flush()
        user = session.get(User, member.user_id)
        owner_password = settings.bootstrap_owner_password.get_secret_value() if settings.bootstrap_owner_password else ""
        if user.system_role != "NONE":
            raise RuntimeError("现有 Owner 用户系统角色异常，不自动修改权限")
        if owner_password and not verify_password(owner_password, user.password_hash):
            user.password_hash = hash_password(owner_password)
            user.password_changed_at = now()

        admin_login = (settings.bootstrap_admin_login or "").strip().lower()
        admin_password = settings.bootstrap_admin_password.get_secret_value() if settings.bootstrap_admin_password else ""
        if not admin_login or not admin_password or len(admin_login) > 120:
            raise RuntimeError("必须配置 BOOTSTRAP_ADMIN_LOGIN 与 BOOTSTRAP_ADMIN_PASSWORD")
        if admin_login == user.login_name:
            raise RuntimeError("管理员账号不能与 Owner 账号相同")
        admin_user = session.scalar(select(User).where(User.login_name == admin_login))
        if admin_user is None:
            admin_user = User(id=uuid4(), login_name=admin_login, display_name="平台管理员",
                              password_hash=hash_password(admin_password), system_role="ADMIN", status="ACTIVE",
                              password_changed_at=now())
            session.add(admin_user); session.flush()
        else:
            if admin_user.system_role != "ADMIN":
                raise RuntimeError("管理员账号名已被非管理员账号使用，不自动提升权限")
            if session.scalar(select(Membership.id).where(Membership.user_id == admin_user.id).limit(1)) is not None:
                raise RuntimeError("管理员账号不能关联门店权限")
            if admin_user.status == "ACTIVE" and not verify_password(admin_password, admin_user.password_hash):
                admin_user.password_hash = hash_password(admin_password)
                admin_user.password_changed_at = now()
        actor = Actor(user.id, member.tenant_id, member.store_id, member.id, user.display_name)
        connections = []
        for platform in PLATFORMS:
            connection = session.scalar(scoped(PlatformConnection, actor).where(PlatformConnection.platform == platform))
            if connection is None:
                connection = PlatformConnection(id=uuid4(), tenant_id=actor.tenant_id, store_id=actor.store_id, platform=platform,
                                                alias=LABELS[platform], status="REGISTERED", binding_version=1, mode_version=1)
                session.add(connection); session.flush()
            connections.append(connection)
        schedule = session.scalar(scoped(ReportSchedule, actor))
        if schedule is None:
            session.add(ReportSchedule(tenant_id=actor.tenant_id, store_id=actor.store_id, schedule_type="DAILY_REPORT",
                                       timezone="Asia/Shanghai", local_time=time(8,30), enabled=True))
        if not settings.mock_enabled:
            return
        from ..runtime.queue import enqueue
        for connection in connections:
            source = session.get(SourceScope, connection.active_source_scope_id) if connection.active_source_scope_id else None
            if source is None and not settings.demo_only:
                continue
            # Real source identities and persisted business facts survive startup.
            if source is not None and source.provider_environment != "LOCAL_MOCK":
                continue
            if source is None or reset_mock:
                start_demo(session, actor, settings, {"expected_mode_version":connection.mode_version,"scenario":"normal"}, platform=connection.platform)
                continue
            batches = session.scalars(select(SyncBatch).where(SyncBatch.source_scope_id == source.id)).all()
            if any((b.coverage or {}).get("mock_seed",{}).get("state") == "COMPLETE" for b in batches):
                continue
            pending = session.scalar(select(TaskRow).where(TaskRow.source_scope_id == source.id, TaskRow.task_type == "sync_store", TaskRow.status.in_(["queued","running"])))
            if pending:
                continue
            context = context_for(connection.platform)
            enqueue(session, actor, connection, source, "sync_store", {"business_date":str(source.fixture_business_date),"as_of":context["as_of"],"seed":True}, "mode_switch")


def main():
    from ..config import get_settings
    from ..db import SessionLocal
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset-mock", action="store_true")
    args = parser.parse_args()
    initialize(SessionLocal, get_settings(), reset_mock=args.reset_mock)


if __name__ == "__main__":
    main()
