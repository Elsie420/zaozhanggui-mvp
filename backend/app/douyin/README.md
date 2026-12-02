# 抖音只读连接器

`DouyinConnector(transport).fetch_snapshot(account_id, poi_id, business_date, as_of)`
返回可 JSON 序列化的规范化事实、逐端点覆盖质量和请求证据。`as_of` 必须带时区；
金额为分整数，平台 ID 为字符串，事件时间为带 UTC 时区的 ISO 字符串。
每个执行任务新建一个 connector 实例。模块不依赖数据库或 Web 框架。

`MockTransport(scenario='normal', fixtures_dir=None, endpoint_faults=None)` 不联网、
不申请 token。默认资源是仓库 `docs/contracts/douyin`；`fixtures_dir` 可传契约根目录
或其 `fixtures` 子目录。所有 manifest 请求保留精确原响应，其余白名单请求在同一
官方格式数据集上筛选、分页。未知端点、参数、账户、门店、游标及非法范围明确失败。
`endpoint_faults={'verifications': 'error-no-app-scope'}` 可独立注入端点故障。

支持 manifest 中全部场景：normal、normal-processing、empty-store、empty-scope、
missing-optional-field、forward-compatible-enum、forward-compatible-field、
error-token-expired、error-no-app-scope、error-no-merchant-auth、error-rate-limit、
network-timeout。演示业务日、截至时点与身份由 `fixture_context()` 读取 manifest，
不读取业务预期结果文件。售后样例仅建立完整业务日的归属，遇与已知日部分重叠的
日内查询会报告 `MOCK_WINDOW_UNSUPPORTED`，不会虚构原始退款时间。

成功响应必须能验证业务错误层、列表与分页终止。分页游标不得回退或循环。
订单分别按创建及更新时间查询，以平台更新时间去重；超过 10000 条的窗口拆分到秒，
仍超限时明确受阻，业务 GET 尝试预算最多 200 次（包含重试）。默认任务截止时间 180 秒。
临时只读错误最多额外重试两次（3/10 秒加少量抖动），尊重 `Retry-After`；
token 错误每个任务只允许刷新后重试一次。权限错误不重试、不切换数据源。

连接器构造器接受三个可选同步回调，默认均为 `None`：

```python
def on_page(*, endpoint, query, raw_batch, evidence_ref, page_count, terminal, next_query):
    ...

def on_call_start(evidence):
    return invocation_handle

def on_call_end(evidence, invocation_handle):
    ...
```

`on_page` 在每页列表与分页推进/终止语义通过验证后、下一次请求前触发；
最后一页及合法终止空页也触发。`endpoint` 为 `shops/products/orders/verifications/refunds`，
`query` 是本页请求，`next_query` 是已验证的下一页请求或终止时的 `None`。
`page_count` 仅在该分页链内递增；订单的创建/更新时间窗及拆分子窗分别计数。
超过一万条而待拆窗的探测响应不是可提交页，不触发该回调。
所有可变参数均为深拷贝，回调修改不会影响连接器。`raw_batch` 包含平台原列表字段，
调用方必须使用归一化白名单后才存库，不应直接保存整页顾客字段。

`on_call_start` 在每次实际业务 GET 尝试前触发，可先以短事务预留调用预算与工具记录；
其返回值原样传给本次 `on_call_end`，未设置 start 时该值为 `None`。
start 证据包含 `id/endpoint/method/path/query/observed_at`；end 再包含 `success/duration_ms`
及可获得的 `http_status/error_class/error_code/logid`。可重试的每次失败也各触发一次 end；
未预期传输异常只记录异常类，不把异常内容放进证据。业务错误解析通过即可记调用成功，
后续列表或分页验证失败仍不会触发页回调。start 回调失败时不发请求；任何回调异常都以
原异常向外传播，不重试、不转换为端点 `UNAVAILABLE`，供调用方及时阻止失效租约提交。

这些钩子使服务层可以逐页规范化、提交事实与检查点；模块自身不提交数据库。
后页失败时前页回调已经发生，但默认整端点返回仍为 `UNAVAILABLE`，不会伪造完整覆盖。
仅设置回调不代表已经具备从检查点续读：服务层仍须保留分页链、窗口和租约信息，
接管可按唯一键安全重读，或另行实现从已存 `next_query` 恢复。

`HttpTransport(client_key, client_secret)` 仅允许 `https://open.douyin.com` 的五项
白名单 GET 端点，token POST 私有，禁止 HTTP 重定向。凭据/token 不进入快照或请求证据。
token 缓存按应用凭据隔离，使用实际 `expires_in`，提前 300 秒刷新，进程内共享缓存与
线程锁保证单飞；多进程/多副本部署前还须实现跨进程缓存和协调，当前不声称支持该能力。
HTTP 连接超时最多 3 秒，读取最多 15 秒，同时受任务剩余预算限制。
内部获取或刷新 token 的 POST 不触发上述业务调用钩子，也不计入 200 次业务 GET 上限。
Live 正式验收前仍须为认证请求定义独立预算与持久化记录，不能声称当前已覆盖全部外部 HTTP。

`HttpTransport.live_ready` 固定为 `False`：token 请求 JSON 编码、`poi_ids` JSON 数组
编码、账户范围、分页、撤权、SKU 关联及退款完成日期边界均需官方环境单独验收。
HTTP 适配器单元测试使用注入的本地 opener，不代表已发出官方请求或取得授权。
未经退款日期边界验收，即使接口调用成功，售后成功日指标仍为 `UNAVAILABLE`。

规则入口在 `app.rules`。成本每项为正整数 `quantity` × 非负整数
`unit_ingredient_cost_fen`，加非负包装成本；本版拒绝小数/字符串数量，避免隐式截断。
最低价向上取整到分且至少 1 分，推荐价向上取整到整元，达标时无推荐涨价。
所有除法使用 Decimal，结果百分比为两位小数字符串。
数据库提交、租约、持久化检查点、跨任务水位和历史修订由服务/任务层负责。
