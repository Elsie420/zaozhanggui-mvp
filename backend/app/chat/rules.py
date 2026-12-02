"""Conservative Chinese intent rules. Uncertain and interrogative input never writes."""
import re


NEGATION = re.compile(r"不要|别(?!的)|不需要|先不|取消|不要再")
QUESTION = re.compile(r"怎么|如何|为什么|吗[？?]?$|是不是|能不能|是否|解释|失败了吗")


def classify(text):
    value = text.strip()
    if NEGATION.search(value) or QUESTION.search(value):
        return "clarify", "我可以查询已有日报、查询套餐、按明确要求同步经营数据，或按现有资料测算套餐。你希望我先做哪一项？"
    if re.search(r"今天|今日", value) and re.search(r"经营|营业|日报|数据", value):
        return "today", "当前演示数据使用明确的业务日期，不等同于今天。请选一个已有日报日期，或告诉我是否要同步今天的数据。"
    if re.search(r"同步", value) and re.search(r"全部|所有|经营数据|数据|平台", value):
        return "sync", None
    if re.search(r"(套餐|商品).*(成本|查询|有哪些|列表)|查询.*(套餐|商品)|看看.*套餐", value):
        return "products", None
    if re.search(r"(测算|建议|生成).*(套餐|草稿)|(套餐|商品).*(测算|调价)", value):
        return "proposal", None
    if re.search(r"经营|日报|营业情况|看看", value):
        return "reports", None
    return "clarify", "我可以查询已有日报、查询套餐、按明确要求同步经营数据，或按现有资料测算套餐。请告诉我你想做什么。"
