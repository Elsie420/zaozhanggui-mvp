# 多平台融合与美团契约基础实施计划

日期：2026-11-17。设计依据：[多平台餐饮到店数据融合设计](../specs/2026-11-17-multiplatform-fusion-design.md)。用户已确认先落文档再开工，并补充默认融合、可分平台看。

目标：交付 P0 文档与 P1 可独立验证的计算／连接器模块。当前目录不是 Git 仓库，直接在工作区实施；不初始化 Git，不创建 worktree。现有抖音运行入口保持其实际状态，新增内核不代表数据库或页面已支持多平台。

## Task 1：文档与来源

- [x] 核对设计、两平台接口说明、美团四份官方 JSON 和淘宝 HTML 外壳的来源及 SHA256。
- [x] 更新文档索引与根 README，标明当前运行基线和扩展阶段。

## Task 2：日报融合内核（测试先行）

- [x] 新建 `backend/tests/test_fusion.py`，先运行确认缺实现失败。
- [x] 在 `backend/app/platforms/fusion.py` 实现 `aggregate_reports`；调用方必须先隔离租户／门店，并选择各连接当前来源的最新日报。
- [x] 验证可加总指标、加权客单价、缺平台与定义不符、全缺为 null、Mock/Live／日期／币种排除、重复平台拒绝、输入不变。
- [x] 验证平均金额使用同时覆盖的金额／订单数平台集合、分母为零、整数分校验和逐平台证据／截至时间。

## Task 3：美团只读 Mock 契约（测试先行）

- [x] 新建 `backend/tests/test_meituan.py`，先运行确认缺实现失败。
- [x] 新建 `backend/app/meituan/{__init__,contracts,connector}.py`。
- [x] 新建 `docs/contracts/meituan/manifest.json` 与正常／空店合成 fixtures，标记 synthetic，绑定 account／poi／业务日；不杜撰官方绑定参数。
- [x] 只开放两个查询 POST 路径；验证成功结构、分页一致性、错误、白名单、绑定、预算和时限。
- [x] 验证菜单几选几、商品不伪造 SKU、券码摘要去重与脱敏、未知状态、跨日、不可把购买价当核销金额。
- [x] 支付与售后能力不可用；核销数量最多 PARTIAL，不能伪装为完整财务覆盖。

## Task 4：验证与阶段记录

- [x] 执行新增测试与现有 `test_douyin.py`、`test_rules.py` 回归。
- [x] 校验新增 JSON、文档链接与官方来源哈希，记录真实执行结果。
- [x] 更新本计划和设计阶段状态，列出数据库／页面尚未接线的边界。

命令：`.\.venv\Scripts\python.exe -m pytest backend/tests/test_fusion.py backend/tests/test_meituan.py backend/tests/test_douyin.py backend/tests/test_rules.py -q`。本机 Python 3.11 已存在；若受沙箱进程权限限制，按执行工具机制申请运行，无需重装依赖。数据库集成测试另需隔离 TEST_DATABASE_URL；本阶段纯测试不能代替其验收。

## 后续实施顺序

P2：新增迁移（不重写冻结的 0002）、扩展平台约束与调度唯一性；修改 common／connections／bootstrap 的显式连接选择；将 executor／observations／sync 的平台分发与落库接通；修正 readiness 迁移版本；由部署入口加锁执行一次 Mock 新代初始化，Live 来源保持持久化。

P3：增加默认 `platform=ALL` 的 overview 查询，选择各当前来源最新同日修订；前端默认融合、单平台筛选、逐平台覆盖与证据、统一套餐列表及显式商品映射；执行 PostgreSQL、浏览器端到端与构建验收。

P4：获取淘宝到店字段级官方契约后再生成 fixtures，接入同一流程。P5：分别验收官方授权、绑定、签名与 Live 口径。不能承诺仅填账号密码即可真实接入。

## 验证记录

2026-11-17 已执行：

- 新增融合测试先见 23 项行为失败；美团测试先见 32 项缺实现失败，再实施。审查新增的异常状态、同券冲突、全部不可解析记录和字段过滤也分别先复现再修复。
- 最终命令：`.\.venv\Scripts\python.exe -m pytest backend/tests/test_meituan.py backend/tests/test_fusion.py backend/tests/test_douyin.py backend/tests/test_rules.py -o addopts= -q --tb=short`。
- 结果：**170 passed in 1.17s**。其中新增 67 项（美团 42、融合 25），现有抖音／规则 103 项。无需下载 Python 或依赖。
- 六个官方快照 SHA256 一致；三个美团合成 JSON 解析通过；文档本地链接已检查。
- 串联结果：抖音 3 张 + 美团观察到的 2 张 = 5 张／PARTIAL；支付额为已覆盖的抖音 316 元／PARTIAL，美团支付缺口明确排除，不能标成完整全店销售额。
- 本阶段未运行数据库迁移、多平台 PostgreSQL 集成、浏览器或容器验收；未接淘宝适配器及任何平台 Live。这些是 P2–P5，不能以本次纯测试替代。
