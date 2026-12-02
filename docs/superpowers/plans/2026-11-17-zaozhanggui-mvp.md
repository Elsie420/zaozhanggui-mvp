# 灶掌柜抖音单店 MVP 执行计划

> **For agentic workers:** 使用 subagent-driven-development 与 dispatching-parallel-agents；每个 Agent 只修改分配文件，先规格审查再质量审查。用户已授权本会话多 Agent 开发，不再重复询问执行方式。

**Goal:** 把通用任务骨架实现为可登录、可同步官方格式 Mock、可看日报、可维护成本、可确认导出套餐草稿的单店产品，并提供魔搭单容器交付路径。

**Architecture:** FastAPI 模块化单体，独立数据库租约 Worker；两种 Transport 共用抖音解析和确定性规则。PostgreSQL 15 以 source scope 隔离数据，React 同源访问，魔搭一个容器管理数据库/API/Worker。

**Tech Stack:** Python 3.11、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 15、React 18、TypeScript、Vite、Docker。

## 依据与复核结果

产品范围以根目录 v2.0 稿为准；物理表与部署以 docs 内两份 v1.0 为准；冲突处理及共享 DTO 见 [实施评审与接口约定](../../灶掌柜-实施评审与接口约定-2026-11-17.md)。原文保持不动。通过审查可以编码；实际云端资源和官方授权是后续部署/Live 闸门。

## 分工和依赖

| 任务 | 负责人 | 文件归属 | 依赖与退出条件 |
| --- | --- | --- | --- |
| A 数据底座 | 数据 Agent | backend/app/models.py、backend/app/domain_models/、backend/alembic/、backend/tests/test_migrations.py | 保留 0001 与旧任务；36 表字段及完整范围约束；空库/旧库迁移可验证 |
| B 契约与规则 | 连接器 Agent | backend/app/douyin/、backend/app/rules/、backend/tests/test_douyin*.py、test_rules.py | 不依赖 A；官方分页与错误解析；正常/空/缺字段/未知状态；金额精确 |
| C 前端 | 页面 Agent | frontend/src/、frontend/index.html、必要 frontend 配置 | 依据 API 契约并行；登录、首页、证据、套餐草稿、连接和任务状态；构建通过 |
| D 集成服务 | 主 Agent | backend/app/config.py、db.py、main.py、identity.py、services/、runtime/、worker.py、backend/scripts/、其余测试 | A+B 后接入；身份、事务、源隔离、seed、租约、草稿版本、幂等与轮询 |
| E 单容器与运维 | 主 Agent，D 稳定后可另委派 | 根 Dockerfile/.dockerignore、deploy/modelscope/、Compose、.env.example、README | Node build + Python + PG15；端口7860；初始化/迁移/账号/seed 顺序；受管停止 |
| F 集成复核 | 独立审查 Agent + 主 Agent | 仅审查或明确修复范围 | 规格审查后质量审查；真 PostgreSQL、HTTP闭环、构建、重启证据 |

前三项互不编辑共享文件。模型 Agent 先发布字段映射，集成代码按模型字段调用；新增字段必须向唯一模型负责人协调。

## A：模型和迁移

- [ ] 定义公共 UUID/时间、T/S 完整范围、36 表字段、金额及状态 CHECK、循环 active source 外键。
- [ ] 保留 0001，增加后续顺序迁移；历史任务填 legacy_echo，不改原 ID、goal、result。
- [ ] 用 PostgreSQL15 测空库 upgrade、旧任务 upgrade、跨店/跨源 FK 拒绝及重复业务键。

```powershell
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml backend/tests/test_migrations.py
```

验收：迁移 head 一致，36 表不含 Alembic 自管表，历史任务仍可查。测试数据库独立于现有 Compose 数据库。

## B：抖音连接器和规则

- [ ] 先写分页循环、业务错误和固定样例指标测试，再实现 Transport/Connector。
- [ ] `MockTransport` 校验账户、路径、方法和 query 白名单，使用官方 JSON 数据集过滤分页；`HttpTransport` 固定官方 host、分离 token、带 deadline 和有限重试。
- [ ] 成功页必须有列表及终止依据；游标重复、结构缺失明确失败；未知字段兼容。
- [ ] 纯函数计算支付事实、核销、售后父单及每项质量，禁止读 expected-results 作为业务数据。
- [ ] 成本使用整数/Decimal，数量乘单价；38/22 推荐40，88/44无需调整；39元不能确认。

```powershell
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml backend/tests/test_douyin.py backend/tests/test_rules.py
```

验收：31600 分、6单、21400分/3核销、2售后；空店为零、失败为不可用、缺字段为部分；Mock 网络调用数0、平台写操作数0。

## C：产品页面

- [ ] 登录及刷新恢复会话，写请求 CSRF，中文错误和禁用/加载状态。
- [ ] 经营首页显示固定业务日、source、截至时间和各项质量，证据抽屉展示不同统计口径。
- [ ] 套餐页编辑成本、生成建议、编辑/校验/确认指定版本、POST导出及下载。
- [ ] 商家连接登记真实账号、展示授权步骤、Mock/Live门槛、正常/空店重置；所有数字和状态来自API。
- [ ] 任务轮询终态停止，失败可重试；手机布局与键盘可访问。

```powershell
npm.cmd --prefix frontend run build
```

验收：TypeScript与生产构建通过；页面操作与真实HTTP接口对照，后端失败不显示成功。

## D：身份、任务和业务闭环

- [ ] 配置必需 Secret/Origin/bootstrap 账号、连接池及预算；修正 pytest 路径，先跑骨架基线。
- [ ] 哈希密码、哈希会话、Origin/CSRF、membership用户一致性、Owner范围依赖；旧匿名任务入口关闭。
- [ ] 事务内创建任务/事件/审计/幂等；claim、续租、fencing、过期接管、deadline与最多两次接管。
- [ ] 同源租约互斥；每页 upsert+checkpoint，完成后规则日报；失败保持覆盖状态与已完成数据。
- [ ] bootstrap/seed脚本和Worker同路径；完成标记、二次执行不覆盖、空店保留、重新演示新source。
- [ ] 套餐输入/成本/草稿不可变版本，更新成本失效确认；确认与导出在锁产品和草稿的事务校验。
- [ ] 日报修订、历史筛源、站内通知；08:30调度持久化，重启最多补最新一期，固定Mock时钟不造实时日报。
- [ ] 无模型Key模板降级；可选模型调用仅传聚合证据，有usage和预算后方可标LLM。

```powershell
.\.venv\Scripts\python.exe -m pytest -c backend/pyproject.toml backend/tests
```

验收：HTTP登录→seed→同步→日报→成本→建议→39元拒绝→40元确认→导出；重复幂等、跨源拒绝、旧租约拒绝、seed不覆盖通过。

## E：魔搭容器

- [ ] 根多阶段Dockerfile构建React并安装PG15、后端、管理器；构建不连接数据库、不含Secret。
- [ ] embedded模式使用持久PGDATA及回环5432；external跳过PGDATA；空目录初始化、损坏目录阻止启动。
- [ ] 先数据库就绪与单点迁移，再账号/seed，再API/Worker；全部长期进程受管理，停止按顺序。
- [ ] readiness检查数据库迁移与Worker；SPA/API404/中文下载/轮询正常；备份恢复为受控运维命令。
- [ ] 本地独立命名卷执行首次启动、重启保留、合法空店重启、数据库丢失后基础样例可重建。

```powershell
docker build -t zaozhanggui:mvp .
```

运行配置由管理员自备，不写入仓库。验收：7860同源、无公开5432、ready实际反映依赖；构建和容器验证分别记录。

## F：审查与发布闸门

- [ ] 独立规格审查，修复遗漏后再代码质量审查。
- [ ] 记录本地测试命令、数量、时间和限制；原文件哈希未改。
- [ ] 魔搭实际账号/资源中验证持久化、Cookie、下载、重启/休眠与出站；未操作则写“待云端验收”。
- [ ] 官方授权、账户与契约证据齐备后独立Live验收；没有证据继续保持Mock并显示原因。

不以提交数、页面数或Mock通过替代完整MVP验收。当前尚未勾选的步骤均为待实施或待验证。
