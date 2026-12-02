"""Explicit allowlist of read and write tools. Implementations call application services."""
from ..services.common import fail


def definitions():
    return [
        {"type": "function", "function": {"name": "get_reports", "description": "查询当前数据源已保存的经营日报", "parameters": {"type": "object", "properties": {"platform": {"type": "string"}}, "required": []}}},
        {"type": "function", "function": {"name": "find_products", "description": "查询当前数据源的商品套餐与已录成本", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "platform": {"type": "string"}}, "required": []}}},
        {"type": "function", "function": {"name": "sync_store", "description": "按老板明确要求同步当前门店经营数据", "parameters": {"type": "object", "properties": {"platform": {"type": "string"}}, "required": ["platform"]}}},
    ]


def execute(name, arguments, context):
    if name not in {"get_reports", "find_products", "sync_store"}:
        fail("UNKNOWN_TOOL", "模型请求了未注册的工具", 422)
    if not isinstance(arguments, dict):
        fail("TOOL_ARGUMENTS_INVALID", "工具参数必须是对象", 422)
    if set(arguments) - ({"platform"} if name != "find_products" else {"platform", "query"}):
        fail("TOOL_ARGUMENTS_INVALID", "工具参数包含未注册字段", 422)
    from .runner import dispatch_tool
    return dispatch_tool(name, arguments, context)
