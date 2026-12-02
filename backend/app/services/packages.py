from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import func, select

from ..models import (CostVersion, DraftConfirmation, DraftExport, DraftVersion,
                      OrderItem, PackageDraft, PackageInput, PlatformProduct, SourceScope)
from ..rules import calculate_package, validate_draft
from ..runtime.queue import enqueue, task_json
from .common import active_source_ids, audit, content_hash, fail, now, scope_values, scoped, source_for


def product_for(session, actor, product_id, *, lock=False):
    sources = active_source_ids(session, actor)
    query = scoped(PlatformProduct, actor).where(PlatformProduct.id == product_id, PlatformProduct.source_scope_id.in_(sources))
    product = session.scalar(query.with_for_update() if lock else query)
    if not product:
        fail("PRODUCT_NOT_FOUND", "当前门店和数据源下没有该商品", 404)
    return product


def latest_input(session, product):
    return session.scalar(select(PackageInput).where(PackageInput.product_id == product.id).order_by(PackageInput.input_version.desc()).limit(1))


def latest_cost(session, product):
    return session.scalar(select(CostVersion).where(CostVersion.product_id == product.id).order_by(CostVersion.cost_version.desc()).limit(1))


def require_single_sku(session, product):
    input_row = latest_input(session, product)
    if (not product.visible or product.support_status == "UNSUPPORTED" or not input_row
            or input_row.package_kind != "SINGLE_SKU_CONFIRMED" or not input_row.platform_sku_id
            or not input_row.sku_evidence.get("owner_confirmed")
            or (product.platform_sku_id and product.platform_sku_id != input_row.platform_sku_id)):
        fail("SKU_CONFIRMATION_REQUIRED", "请先完成受支持商品的单 SKU 绑定与套餐资料确认")
    return input_row


def calculation_for(input_row, cost):
    if not input_row or not cost:
        return None
    quantities = {item["item_key"]: item for item in input_row.package_content["contents"]}
    contents = [{"quantity": int(Decimal(quantities[item["item_key"]]["quantity"])), "unit_ingredient_cost_fen": item["unit_ingredient_cost_fen"]} for item in cost.ingredient_costs["items"]]
    result = calculate_package(contents, cost.packaging_cost_fen, cost.reference_price_fen, cost.target_margin_bps)
    result["current_margin_bps"] = int(Decimal(result["current_margin_percent"]) * 100)
    return result


def product_json(session, product):
    input_row, cost = latest_input(session, product), latest_cost(session, product)
    calculation = calculation_for(input_row, cost)
    package_input = None
    if input_row and cost:
        costs = {item["item_key"]: item["unit_ingredient_cost_fen"] for item in cost.ingredient_costs["items"]}
        package_input = {"id": str(input_row.id), "input_version": input_row.input_version,
                         "package_name": input_row.package_content["package_name"],
                         "contents": [{"name": i["name"], "quantity": int(Decimal(i["quantity"])), "unit_ingredient_cost_fen": costs[i["item_key"]]} for i in input_row.package_content["contents"]],
                         "single_sku_confirmed": input_row.package_kind == "SINGLE_SKU_CONFIRMED",
                         "packaging_cost_fen": cost.packaging_cost_fen, "reference_price_fen": cost.reference_price_fen,
                         "target_margin_bps": cost.target_margin_bps,
                         "source": input_row.source_kind, "confirmed_at": input_row.confirmed_at.isoformat()}
    draft = session.scalar(select(PackageDraft).where(PackageDraft.product_id == product.id).order_by(PackageDraft.created_at.desc()).limit(1))
    return {"id": str(product.id), "platform":session.get(SourceScope,product.source_scope_id).platform, "platform_product_id": product.platform_product_id,
            "name": product.name, "support_status": product.support_status, "package_input": package_input,
            "cost": calculation, "proposal": calculation, "draft": draft_json(session, draft) if draft else None}


def save_input(session, actor, product, payload, *, source_kind="OWNER_INPUT"):
    if product.support_status == "UNSUPPORTED":
        fail("PRODUCT_UNSUPPORTED", "本版仅支持普通单 SKU 套餐")
    contents = payload["contents"]
    if not contents or len(contents) > 50 or not payload["package_name"].strip() or len(payload["package_name"].strip()) > 60:
        fail("INPUT_INVALID", "套餐名称限 1–60 字，内容限 1–50 项", 422)
    for item in contents:
        if not item["name"].strip() or len(item["name"]) > 100:
            fail("INPUT_INVALID", "请填写有效的菜品名称", 422)
    try:
        calculation = calculate_package(contents, payload["packaging_cost_fen"], payload["reference_price_fen"], payload["target_margin_bps"])
    except ValueError as exc:
        fail("INPUT_INVALID", str(exc), 422)
    evidence = []
    sku = product.platform_sku_id
    if sku:
        evidence = [{"type": "PRODUCT", "id": str(product.id), "sku_id": sku}]
    else:
        items = session.scalars(select(OrderItem).where(OrderItem.product_id == product.id, OrderItem.platform_sku_id.is_not(None))).all()
        skus = {item.platform_sku_id for item in items}
        if len(skus) == 1:
            sku = next(iter(skus))
            evidence = [{"type": "ORDER_ITEM", "id": str(item.id), "sku_id": sku} for item in items]
    confirmed = payload["single_sku_confirmed"] and bool(sku)
    if payload["single_sku_confirmed"] and not sku:
        fail("SKU_EVIDENCE_REQUIRED", "缺少唯一 SKU 的平台证据，请先作为内部未映射套餐保存")
    old_input, old_cost = latest_input(session, product), latest_cost(session, product)
    version = 1 if old_input is None else old_input.input_version + 1
    content = {"package_name": payload["package_name"].strip(), "contents": [
        {"item_key": content_hash({"version": version, "index": index, "name": item["name"]}), "name": item["name"].strip(), "quantity": str(item["quantity"])}
        for index, item in enumerate(contents)]}
    input_row = PackageInput(id=uuid4(), **scope_values(actor, product.source_scope_id), product_id=product.id, input_version=version,
                             package_kind="SINGLE_SKU_CONFIRMED" if confirmed else "INTERNAL_UNMAPPED", platform_sku_id=sku if confirmed else None,
                             sku_evidence={"refs": evidence, "owner_confirmed": confirmed}, package_content=content,
                             input_hash=content_hash(content), confirmed_by=actor.user_id, confirmed_at=now(), source_kind=source_kind)
    session.add(input_row)
    session.flush()
    cost = CostVersion(id=uuid4(), **scope_values(actor, product.source_scope_id), product_id=product.id, package_input_id=input_row.id,
                       cost_version=1 if old_cost is None else old_cost.cost_version+1,
                       ingredient_costs={"items": [{"item_key": row["item_key"], "unit_ingredient_cost_fen": item["unit_ingredient_cost_fen"], "cost_fen": item["quantity"]*item["unit_ingredient_cost_fen"], "source": source_kind}
                                                   for row, item in zip(content["contents"], contents)]},
                       packaging_cost_fen=payload["packaging_cost_fen"], total_cost_fen=calculation["total_cost_fen"],
                       reference_price_fen=payload["reference_price_fen"], target_margin_bps=payload["target_margin_bps"],
                       applicable_from=now().date(), confirmed_by=actor.user_id, confirmed_at=now(),
                       input_hash=content_hash({"input": str(input_row.id), "costs": payload}), source_kind=source_kind)
    session.add(cost)
    for draft in session.scalars(select(PackageDraft).where(PackageDraft.product_id == product.id).order_by(PackageDraft.id).with_for_update()):
        draft.current_confirmation_id, draft.status = None, "DRAFT"
        draft.row_version += 1
    audit(session, actor, "SAVE_PACKAGE_INPUT", "product", product.id, product.source_scope_id, {"input_version": version, "cost_version": cost.cost_version})
    session.flush()
    return product_json(session, product)


def draft_json(session, draft):
    version = session.scalar(select(DraftVersion).where(DraftVersion.draft_id == draft.id, DraftVersion.version == draft.current_version))
    input_row, cost = session.get(PackageInput, version.package_input_id), session.get(CostVersion, version.cost_version_id)
    calculation = calculation_for(input_row, cost)
    mode = "MOCK" if session.get(SourceScope, draft.source_scope_id).provider_environment == "LOCAL_MOCK" else "LIVE"
    current_cost = latest_cost(session, session.get(PlatformProduct, draft.product_id))
    valid = validate_draft(version.proposed_price_fen, calculation)
    if current_cost.id != cost.id:
        valid = {"valid": False, "errors": valid["errors"] + ["成本或套餐资料已更新，请重新生成建议"]}
    return {"id": str(draft.id), "product_id": str(draft.product_id), "version": draft.current_version,
            "status": draft.status, "platform":session.get(SourceScope,draft.source_scope_id).platform, "content_hash": version.content_hash,
            "content": {"title": version.title, "description": version.description, "price_fen": version.proposed_price_fen},
            "calculation": calculation, "validation": valid, "source_scope_id": str(draft.source_scope_id), "mode": mode}


def draft_for(session, actor, draft_id, *, lock=False):
    sources = active_source_ids(session, actor)
    draft = session.scalar(scoped(PackageDraft, actor).where(PackageDraft.id == draft_id, PackageDraft.source_scope_id.in_(sources)))
    if not draft:
        fail("DRAFT_NOT_FOUND", "当前门店和数据源下没有该草稿", 404)
    if lock:
        session.scalar(select(PlatformProduct).where(PlatformProduct.id == draft.product_id).with_for_update())
        draft = session.scalar(select(PackageDraft).where(PackageDraft.id == draft.id).with_for_update().execution_options(populate_existing=True))
    return draft


def add_version(session, actor, draft, input_row, cost, title, description, price, *, agent=False):
    calculation = calculation_for(input_row, cost)
    validation = validate_draft(price, calculation)
    content = {"title": title, "description": description, "price_fen": price, "package": input_row.package_content}
    version = DraftVersion(id=uuid4(), **scope_values(actor, draft.source_scope_id), draft_id=draft.id, product_id=draft.product_id,
                           version=draft.current_version, package_input_id=input_row.id, cost_version_id=cost.id,
                           input_hash=cost.input_hash, content_hash=content_hash(content), rule_version="2026-11-17.r1",
                           title=title, description=description, content=content, proposed_price_fen=price,
                           minimum_price_fen=calculation["minimum_price_fen"], validation_status="PASSED" if validation["valid"] else "FAILED",
                           validation_result=validation, author_type="AGENT" if agent else "OWNER", author_user_id=None if agent else actor.user_id,
                           summary_mode="TEMPLATE" if agent else "OWNER_EDIT")
    session.add(version)
    draft.current_confirmation_id, draft.status = None, "VALIDATED" if validation["valid"] else "DRAFT"
    session.flush()
    return version


def propose(session, actor, product, task):
    require_single_sku(session, product)
    input_row, cost = latest_input(session, product), latest_cost(session, product)
    if not input_row or not cost:
        fail("COST_INPUT_REQUIRED", "请先补齐套餐内容、成本、参考价与目标毛利率")
    calculation = calculation_for(input_row, cost)
    if calculation["recommended_price_fen"] is None:
        return {"product_id": str(product.id), "no_change_needed": True, "calculation": calculation, "message": "已达到食材及包装毛利率目标，无需调价"}
    draft = PackageDraft(id=uuid4(), **scope_values(actor, product.source_scope_id), product_id=product.id, origin_task_id=task.id,
                         current_version=1, status="DRAFT")
    session.add(draft)
    session.flush()
    title = input_row.package_content["package_name"][:60]
    description = "；".join(f'{i["name"]} × {i["quantity"]}' for i in input_row.package_content["contents"])
    description += "。此为内部优化草稿，使用规则与平台字段需商家核实，尚未发布。"
    add_version(session, actor, draft, input_row, cost, title, description, calculation["recommended_price_fen"], agent=True)
    audit(session, actor, "GENERATE_DRAFT", "draft", draft.id, draft.source_scope_id)
    return {"draft_id": str(draft.id), "no_change_needed": False, "calculation": calculation}


def edit(session, actor, draft, payload):
    if draft.current_version != payload["expected_version"]:
        fail("DRAFT_VERSION_CONFLICT", "草稿已更新，请刷新后再编辑")
    title, description = payload["title"].strip(), payload["description"].strip()
    if not 1 <= len(title) <= 60 or len(description) > 4000 or payload["price_fen"] <= 0:
        fail("DRAFT_CONTENT_INVALID", "请检查标题、描述和售价", 422)
    product = session.get(PlatformProduct, draft.product_id)
    draft.current_version += 1
    add_version(session, actor, draft, latest_input(session, product), latest_cost(session, product), title, description, payload["price_fen"])
    audit(session, actor, "EDIT_DRAFT", "draft", draft.id, draft.source_scope_id, {"version": draft.current_version})
    return draft_json(session, draft)


def validate_current(session, draft, expected_version):
    if draft.current_version != expected_version:
        fail("DRAFT_VERSION_CONFLICT", "草稿已更新，请刷新后重试")
    version = session.scalar(select(DraftVersion).where(DraftVersion.draft_id == draft.id, DraftVersion.version == draft.current_version))
    product = session.get(PlatformProduct, draft.product_id)
    require_single_sku(session, product)
    input_row, cost = latest_input(session, product), latest_cost(session, product)
    if version.package_input_id != input_row.id or version.cost_version_id != cost.id:
        fail("COST_VERSION_CHANGED", "套餐资料或成本已更新，请重新生成或编辑草稿")
    result = validate_draft(version.proposed_price_fen, calculation_for(input_row, cost))
    if not result["valid"]:
        fail("DRAFT_VALIDATION_FAILED", "；".join(result["errors"]))
    return version


def confirm(session, actor, draft, payload):
    version = validate_current(session, draft, payload["expected_version"])
    if version.content_hash != payload["content_hash"]:
        fail("CONTENT_HASH_MISMATCH", "确认内容已变化，请刷新后检查")
    confirmation = session.scalar(select(DraftConfirmation).where(DraftConfirmation.draft_version_id == version.id))
    if not confirmation:
        confirmation = DraftConfirmation(id=uuid4(), **scope_values(actor, draft.source_scope_id), draft_id=draft.id,
                                         draft_version_id=version.id, confirmed_version=version.version, content_hash=version.content_hash,
                                         confirmed_by=actor.user_id, confirmed_at=now())
        session.add(confirmation)
        session.flush()
    draft.status, draft.current_confirmation_id = "CONFIRMED", confirmation.id
    audit(session, actor, "CONFIRM_DRAFT", "draft", draft.id, draft.source_scope_id, {"version": version.version})
    session.flush()
    return draft_json(session, draft)


def export(session, actor, draft, payload):
    version = validate_current(session, draft, payload["expected_version"])
    if draft.status != "CONFIRMED" or not draft.current_confirmation_id:
        fail("CONFIRMATION_REQUIRED", "请先确认当前草稿版本")
    old = session.scalar(select(DraftExport).where(DraftExport.confirmation_id == draft.current_confirmation_id, DraftExport.format == "MARKDOWN_UTF8"))
    if old:
        return {"id": str(old.id), "download_url": f"/api/v1/exports/{old.id}/download"}
    calculation = calculation_for(session.get(PackageInput, version.package_input_id), session.get(CostVersion, version.cost_version_id))
    source = session.get(SourceScope, draft.source_scope_id)
    source_label = "MOCK（模拟数据）" if source.provider_environment == "LOCAL_MOCK" else "LIVE（真实数据）"
    content = (f"# {version.title}\n\n{version.description}\n\n"
               f"售价：{version.proposed_price_fen / 100:.2f} 元\n\n"
               f"食材与包装成本：{calculation['total_cost_fen'] / 100:.2f} 元；目标毛利率：{calculation['target_margin_bps'] / 100:.2f}%\n\n"
               f"数据来源：{source_label}；数据源：{draft.source_scope_id}\n\n草稿版本：{version.version}；内容哈希：{version.content_hash}\n\n"
               "此文件为商家确认的内部草稿，尚未发布到抖音。成本口径不包含人工、房租、平台费等，不能视为净利润。\n")
    row = DraftExport(id=uuid4(), **scope_values(actor, draft.source_scope_id), draft_id=draft.id, draft_version_id=version.id,
                      confirmation_id=draft.current_confirmation_id, format="MARKDOWN_UTF8", filename=f"package-{draft.id}-v{version.version}.md",
                      content=content, content_sha256=sha256(content.encode("utf-8")).hexdigest(), exported_by=actor.user_id)
    session.add(row)
    audit(session, actor, "EXPORT_DRAFT", "export", row.id, draft.source_scope_id, {"version": version.version})
    session.flush()
    return {"id": str(row.id), "download_url": f"/api/v1/exports/{row.id}/download"}
