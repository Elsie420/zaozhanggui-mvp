# 官方字段资料

`2026-11-17/manifest.json` 区分最初 HTML 外壳、官方文档服务正文和定位用前端资源。原始 JSON 保留官方返回，包括可选字段、类型、中文说明、示例和错误码槽位；`docs/contracts/taobao-shangou/official-fields.json` 提供只读方法的字段路径视图。

获取流程：官方门户 HTML → `app-list.json` → `base-app-config.json` → `documents.js/apiList.js` → 官方 `DocGenerationService/AssistantService`。公开文档服务使用 NCP 2.0 请求，`id` 和 `X-Eleme-RequestID` 同为大写无连字符 UUID，`metas.appName=Odin`。读取文档无需商家令牌，不代表业务 API 已获授权。

`coupon-api-directory.json` 记录旧目录 ID 实际返回外卖订单服务的事实，不能用于到店 Mock。商品、账单、核销、门店的业务字段来自各自 `coupon*` 服务 JSON。未执行任何真实核销、退券、商品写入或商家资料读取。
