"""Durable worker turn runner and shared business-service tool implementations."""
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from fastapi import HTTPException

from ..identity import authenticate
from ..models import (ChatAction, ChatConversation, ChatMessage, PackageDraft, PlatformConnection, PlatformProduct,
                      SourceScope, TaskRow)
from ..platforms.registry import PLATFORMS
from ..runtime.queue import enqueue, event, finish, fenced, yield_task
from ..services import packages, reports
from ..services.common import Actor, active_source_ids, now, scope_values
from ..services.common import content_hash
from ..services.sync import actor_for_task
from . import rules
from .provider import ProviderError, complete, decrypt_key
from .tools import definitions


def _scope_sources(session, actor, platform, mode, source_scope_ids=None):
    if source_scope_ids is None:
        if platform == "ALL":
            return active_source_ids(session, actor, mode=mode)
        return active_source_ids(session, actor, platform=platform, mode=mode)
    ids = [UUID(value) for value in source_scope_ids]
    query = select(SourceScope.id).where(SourceScope.id.in_(ids),
        SourceScope.tenant_id == actor.tenant_id, SourceScope.store_id == actor.store_id)
    if platform != "ALL":
        query = query.where(SourceScope.platform == platform)
    if mode == "MOCK":
        query = query.where(SourceScope.provider_environment == "LOCAL_MOCK")
    elif mode == "LIVE":
        query = query.where(SourceScope.provider_environment != "LOCAL_MOCK")
    return list(session.scalars(query))


def _enqueue_sync(session, actor, platform, mode, source_scope_ids=None):
    if platform == "ALL":
        candidates = [(p, _scope_sources(session, actor, p, mode, source_scope_ids)) for p in PLATFORMS]
    else:
        candidates = [(platform, _scope_sources(session, actor, platform, mode, source_scope_ids))]
    ids = []
    for selected_platform, sources in candidates:
        for source_id in sources:
            source = session.get(SourceScope, source_id)
            connection = session.get(PlatformConnection, source.connection_id)
            task = enqueue(session, actor, connection, source, "sync_store", {}, trigger="agent")
            ids.append(str(task.id))
    return ids


def _dispatch_tool_in_session(session, name, arguments, context):
    platform, mode = context["platform"], context["mode"]
    actor = context["actor"]
    if name == "get_reports":
        selected = arguments.get("platform", platform)
        result = reports.list_reports(session, actor, platform=selected, mode=mode)
        return {"count": len(result), "reports": result[:12]}
    if name == "find_products":
        selected = arguments.get("platform", platform)
        sources = _scope_sources(session, actor, selected, mode, context.get("source_scope_ids"))
        query = arguments.get("query", "").strip().lower()
        rows = session.scalars(select(PlatformProduct).where(
            PlatformProduct.tenant_id == actor.tenant_id, PlatformProduct.store_id == actor.store_id,
            PlatformProduct.source_scope_id.in_(sources), PlatformProduct.visible.is_(True)).order_by(PlatformProduct.name).limit(100)).all()
        values = [packages.product_json(session, row) for row in rows if not query or query in row.name.lower()]
        return {"count": len(values), "products": values[:30]}
    if name == "sync_store":
        if not context.get("authorized_sync"):
            raise HTTPException(403, detail={"code": "TOOL_SCOPE_DENIED", "message": "本轮请求没有授权同步，未执行写操作"})
        selected = arguments.get("platform", platform)
        if selected not in {*PLATFORMS, "ALL"}:
            raise HTTPException(422, detail={"code": "PLATFORM_UNSUPPORTED", "message": "不支持的平台"})
        task_ids = _enqueue_sync(session, actor, selected, mode, context.get("source_scope_ids"))
        return {"task_ids": task_ids, "count": len(task_ids)}
    raise HTTPException(422, detail={"code": "UNKNOWN_TOOL", "message": "工具未注册"})


def dispatch_tool(name, arguments, context):
    """Allowlisted tools call reports/packages/queue services directly, never HTTP routes."""
    if context.get("_session") is not None:
        return _dispatch_tool_in_session(context["_session"], name, arguments, context)
    with context["session_factory"].begin() as session:
        return _dispatch_tool_in_session(session, name, arguments, context)


def _rule_action(text):
    return rules.classify(text)


def _format_reply(action, result):
    if action == "reports":
        rows = result.get("reports", [])
        if not rows:
            return "当前数据源没有已保存的经营日报。需要时可以按你明确的要求同步数据。", []
        report = rows[0]
        return f"{report['business_date']} {report['platform']}（{report['mode']}）经营日报，数据质量：{report['quality']}。", [{"type": "report", "title": "经营日报", "data": report}]
    if action == "products":
        rows = result.get("products", [])
        if not rows:
            return "当前数据源没有匹配的套餐。", []
        if len(rows) > 1:
            options = [{"id": row["id"], "label": row["name"], "text": row["name"]} for row in rows[:10]]
            return "找到了多个套餐，请选择一个。", [{"type": "choices", "title": "选择套餐", "data": {"options": options}}]
        product = rows[0]
        return f"查询到套餐“{product['name']}”。已录成本：{product['cost']['total_cost_fen'] / 100:.2f} 元。" if product.get("cost") else f"查询到套餐“{product['name']}”，尚未录入完整成本资料。", [{"type": "product", "title": product["name"], "data": product}]
    return "已查询业务结果。", []


def _execute_rules(action, text, context):
    if action == "reports":
        return dispatch_tool("get_reports", {}, context)
    if action == "products":
        return dispatch_tool("find_products", {"query": ""}, context)
    if action == "sync":
        return dispatch_tool("sync_store", {"platform": context["platform"]}, context)
    if action == "proposal":
        products = dispatch_tool("find_products", {"query": ""}, context).get("products", [])
        if len(products) != 1:
            if not products:
                return "当前数据源没有可测算套餐。", [{"type": "choices", "title": "选择操作", "data": {"options": [{"id": "query", "label": "查询套餐", "text": "查询套餐"}]}}]
            return _format_reply("products", {"products": products})
        product = products[0]
        if not product.get("package_input") or not product.get("cost"):
            return f"套餐“{product['name']}”缺少已确认的套餐资料或成本，请先补齐并确认资料。", [{"type": "product", "title": product["name"], "data": product}]
        # The deterministic proposal is submitted only for an explicit request.
        from ..services.packages import require_single_sku
        def enqueue_proposal(session):
            current = packages.product_for(session, context["actor"], UUID(product["id"]), lock=True)
            require_single_sku(session, current)
            source = session.get(SourceScope, current.source_scope_id)
            if source.id not in {UUID(value) for value in context.get("source_scope_ids", [])}:
                raise HTTPException(409, detail={"code": "SOURCE_SCOPE_CHANGED", "message": "本轮数据源已变化，请重新发送请求"})
            connection = session.get(PlatformConnection, source.connection_id)
            task = enqueue(session, context["actor"], connection, source, "propose_package",
                           {"product_id": str(current.id)}, trigger="agent")
            return {"task_ids": [str(task.id)], "product_id": str(current.id)}
        if context.get("_session") is not None:
            return enqueue_proposal(context["_session"])
        with context["session_factory"].begin() as session:
            return enqueue_proposal(session)
    return None


def _model_turn(config, settings, text, context):
    if not config.get("enabled") or not config.get("api_key_ciphertext") or not config.get("capabilities", {}).get("verified"):
        raise ProviderError("模型未配置或能力未经验证")
    api_key = decrypt_key(settings, config["api_key_ciphertext"])
    messages = [{"role": "system", "content": "你是灶掌柜小灶。只可调用提供的业务工具；写操作仅在用户明确要求时执行。不要声称工具结果之外的事实。"},
                {"role": "user", "content": text}]
    usage_tokens = 0
    tool_count = 0
    for _ in range(6):
        response, message = complete(config, api_key, messages, definitions(), timeout=10)
        usage = response.get("usage") or {}
        usage_tokens += int(usage.get("prompt_tokens", 0) or 0) + int(usage.get("completion_tokens", 0) or 0)
        if not usage_tokens:
            usage_tokens = max(1, sum(len(str(item.get("content", ""))) for item in messages) // 4)
        if usage_tokens > 14000:
            raise ProviderError("本轮已达到模型令牌预算上限")
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            return (message.get("content") or "已完成查询。"), [], usage_tokens
        messages.append(message)
        for call in tool_calls:
            tool_count += 1
            if tool_count > 12:
                raise ProviderError("本轮工具调用次数已达上限")
            function = call.get("function") or {}
            name = function.get("name")
            import json
            try:
                args = json.loads(function.get("arguments") or "{}")
            except ValueError as exc:
                raise ProviderError("模型工具参数格式无效") from exc
            from .tools import execute
            result = execute(name, args, context)
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": __import__("json").dumps(result, ensure_ascii=False, default=str)[:12000]})
    raise ProviderError("本轮模型请求次数已达上限")


def execute_agent(session_factory, settings, lease):
    with session_factory() as session:
        task = session.get(TaskRow, lease.task_id)
        payload = dict(task.input_snapshot)
        actor = actor_for_task(session, task)
        user_message = session.get(ChatMessage, UUID(payload["user_message_id"]))
        assistant = session.get(ChatMessage, UUID(payload["assistant_message_id"]))
        conversation = session.get(ChatConversation, UUID(payload["conversation_id"]))
        config = dict(payload.get("model_config", {}))
        checkpoint = dict(task.checkpoint or {})
    action, clarification = _rule_action(payload["text"])
    context = {"session_factory": session_factory, "actor": actor, "platform": payload["platform"],
               "mode": payload["mode"], "source_scope_ids": payload.get("source_scope_ids", [payload["source_scope_id"]]),
               "authorized_sync": action == "sync"}
    user_text = payload["text"]
    message_text, cards, execution_mode, fallback = "", [], "rules", None

    if action == "clarify" or action == "today":
        message_text = clarification
    else:
        model_failed = None
        # Refusals/questions are handled before model execution so a tool call
        # cannot reinterpret a negated or interrogative request as authorization.
        # Writes are authorized and dispatched by deterministic rules. The model
        # may help with reads, but cannot schedule a write before a later fallback.
        if action != "sync" and not checkpoint.get("model_done") and config.get("enabled"):
            try:
                message_text, cards, token_estimate = _model_turn(config, settings, user_text, context)
                execution_mode = "model"
                checkpoint["model_done"] = True
                checkpoint["tokens_used"] = min(14000, checkpoint.get("tokens_used", 0) + token_estimate)
            except ProviderError as exc:
                model_failed = str(exc)[:400]
                fallback = "模型未在10秒内返回完整有效结果，已切换规则模式" if "10秒" in model_failed else "模型暂不可用，已切换规则模式"
        if not message_text:
            if action == "sync" and not checkpoint.get("child_task_ids"):
                with session_factory.begin() as session:
                    task_row = fenced(session, lease)
                    task_ids = _enqueue_sync(session, actor, payload["platform"], payload["mode"],
                                             context["source_scope_ids"])
                    checkpoint["child_task_ids"] = task_ids
                    checkpoint["action"] = "sync"
                    checkpoint["model_done"] = True
                    task_row.checkpoint = checkpoint
                    assistant_row = session.get(ChatMessage, UUID(payload["assistant_message_id"]))
                    assistant_row.status = "waiting"
                    assistant_row.execution_mode, assistant_row.fallback_reason = execution_mode, fallback
                    event(session, task_row, "WAITING_CHILDREN", "已创建同步任务，等待实际执行", child_task_ids=task_ids)
                    yield_task(session, lease, delay_seconds=0)
                return
            if action == "proposal" and not checkpoint.get("child_task_ids"):
                with session_factory.begin() as session:
                    task_row = fenced(session, lease)
                    result = _execute_rules(action, user_text, {**context, "_session": session})
                    if isinstance(result, tuple):
                        message_text, cards = result
                    elif result:
                        checkpoint["child_task_ids"] = result["task_ids"]
                        checkpoint["action"] = "proposal"
                        checkpoint["model_done"] = True
                        task_row.checkpoint = checkpoint
                        assistant_row = session.get(ChatMessage, UUID(payload["assistant_message_id"]))
                        assistant_row.status = "waiting"
                        assistant_row.execution_mode, assistant_row.fallback_reason = execution_mode, fallback
                        event(session, task_row, "WAITING_CHILDREN", "套餐资料完整，已提交规则测算任务", child_task_ids=result["task_ids"])
                        yield_task(session, lease, delay_seconds=0)
                        return
            elif not checkpoint.get("child_task_ids"):
                result = _execute_rules(action, user_text, context)
                message_text, cards = _format_reply(action, result)
            if model_failed and fallback is None:
                fallback = "模型暂不可用，已切换规则模式"

    if checkpoint.get("child_task_ids"):
        from ..runtime.queue import TERMINAL
        with session_factory() as session:
            children = [session.get(TaskRow, UUID(value)) for value in checkpoint["child_task_ids"]]
            unfinished = [child for child in children if child and child.status not in TERMINAL]
            outcomes = [{"task_id": str(child.id), "task_type": child.task_type, "status": child.status,
                         "result": child.result_ref, "error": child.error_message} for child in children if child]
        if unfinished:
            with session_factory.begin() as session:
                task_row = fenced(session, lease)
                yield_task(session, lease, delay_seconds=1)
            return
        succeeded = sum(row["status"] == "succeeded" for row in outcomes)
        if checkpoint.get("action") == "proposal" and outcomes and outcomes[0].get("status") == "succeeded":
            draft_id = (outcomes[0].get("result") or {}).get("draft_id")
            if draft_id:
                with session_factory.begin() as session:
                    task_row = fenced(session, lease)
                    from ..services.packages import draft_for, draft_json
                    draft = draft_for(session, actor, UUID(draft_id))
                    draft_data = draft_json(session, draft)
                    action_row = ChatAction(tenant_id=actor.tenant_id, store_id=actor.store_id,
                        source_scope_id=draft.source_scope_id, conversation_id=UUID(payload["conversation_id"]),
                        owner_user_id=actor.user_id, action_type="confirm_draft", object_id=draft.id,
                        object_version=draft.current_version, summary_hash=content_hash(draft_data),
                        payload={"expected_version": draft.current_version, "content_hash": draft_data["content_hash"]},
                        expires_at=now() + timedelta(minutes=15))
                    session.add(action_row)
                    session.flush()
                    assistant = session.get(ChatMessage, UUID(payload["assistant_message_id"]))
                    assistant.text = "规则测算已完成，以下为内部草稿预览。确认卡绑定当前草稿版本，有效期15分钟。"
                    assistant.cards = [
                        {"type": "draft", "title": "套餐草稿预览", "data": draft_data},
                        {"type": "action", "title": "确认此草稿", "data": {"action_id": str(action_row.id), "summary": f"确认草稿《{draft_data['content']['title']}》v{draft.current_version}", "expires_at": action_row.expires_at.isoformat()}},
                    ]
                    assistant.status, assistant.execution_mode = "succeeded", execution_mode
                    assistant.fallback_reason = fallback
                    finish(session, lease, "succeeded", {"message_id": str(assistant.id), "draft_id": draft_id})
                return
        message_text = f"业务任务已结束：{succeeded}/{len(outcomes)} 个平台完成。"
        cards = [{"type": "tasks", "title": "业务任务结果", "data": {"tasks": outcomes}}]
        status = "succeeded" if succeeded == len(outcomes) and outcomes else "partial" if succeeded else "failed"
    else:
        status = "succeeded"

    with session_factory.begin() as session:
        task_row = fenced(session, lease)
        assistant_row = session.get(ChatMessage, UUID(payload["assistant_message_id"]))
        assistant_row.text, assistant_row.cards = message_text[:4000], cards
        assistant_row.status, assistant_row.execution_mode = status, execution_mode
        assistant_row.fallback_reason = fallback
        task_row.checkpoint = checkpoint
        finish(session, lease, status, {"message_id": str(assistant_row.id), "card_count": len(cards)})
