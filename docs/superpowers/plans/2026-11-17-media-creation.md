# 内容创作首版 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有灶掌柜工作台中增加 openai-next 生图和实拍优先的固定模板成片，保留现有经营流程并同步文件清单。

**Architecture:** 媒体路由复用现有认证、CSRF 和门店权限；在现有数据库追加媒体表，使用同一持久卷中的媒体目录和单并发 Worker，复用现有 Python 环境。魔搭仍为根 Dockerfile 构建的同一容器、同一创空间、7860 端口，媒体 Worker 由同一 Supervisor 管理。模型适配器只做生成与查询，排版、分镜和 FFmpeg 渲染分离。前端只在内容创作页加载媒体状态，复用现有样式和基础组件。

**Tech Stack:** FastAPI、SQLAlchemy、PostgreSQL/Alembic、httpx、Pillow、FFmpeg、React、TypeScript、Vite。

当前目录没有 Git 元数据，直接在现有工作区实现；不初始化仓库、不创建虚假的提交或 worktree。用户已授权复核后直接实施，无需再次选择执行方式。

## 复核结论和接口约定

- 新迁移 `0004_media_creation` 接续现有 `0003_multiplatform`，仅增加媒体表；健康检查使用当前迁移版本，媒体配置不参与原业务健康检查。
- 上传路由独立限制 50 MB/文件，200 MB/请求；其余接口保持现有 128 KB 限制。验证文件实际解码，禁用 FFmpeg 外部网络协议。
- `GET /api/v1/media/status` 返回 `enabled`、`configured`、`image_ready`、`video_ready`、`message`、`limits`。
- `POST /api/v1/media/assets` multipart 字段 `file`，返回素材记录。素材标签在作品提交时给定。
- `GET /api/v1/media/works` 返回作品数组；`POST /api/v1/media/works` 带持久幂等键返回新作品。
- 创建作品 JSON：`kind: image|video`、`title`、`selling_points`、`price_text`、`assets: [{asset_id,tag:dish|making|store}]`、`allow_ai: boolean`、可选 `package_id`。
- 作品：`id`、`kind`、`status: queued|running|succeeded|failed|unknown`、文案、`progress`、`error`、`created_at`、`assets`、`output_url`、`cover_url`。
- `GET /api/v1/media/works/{id}` 查询状态；`POST /api/v1/media/works/{id}/render` 修改文案/复用产物重新渲染；`POST /api/v1/media/works/{id}/retry` 仅恢复可安全重试步骤。
- `GET /api/v1/media/assets/{id}/download` 校验归属再返回文件，支持内联预览；下载参数 `download=true`。
- 图片 POST `/v1/images/generations` 使用 `gpt-image-2`、`prompt` 和 `size=1024x1024`。视频 POST `/hailuo/v2/video_generation` 使用 `MiniMax-H3`、5 秒/768P/16:9，保存 `task_id` 后每 5 秒查询 `/hailuo/v2/query/video_generation/{task_id}`，完成读取 `task.content.url`。网络断开未获任务号时标记 unknown，不自动重发。
- 固定 20 秒竖版 H.264 视频；字幕来自填写文案，静音；优先实拍，缺镜头最多补一个 4 秒文生镜头；封面本地排版。原素材/模型结果保留，重排版不收费。
- 首版日调用次数限额、总磁盘限额、超时/线程限制；不虚构费用、不用样例冒充真实结果。

## Task 1：媒体后端与可恢复执行

**Files:** 新增 `backend/app/media/{__init__,models,schemas,provider,storage,health,render,service,routes,worker,body_limit,idempotency}.py`，新增 `backend/alembic/versions/0004_media_creation.py`，修改 `backend/app/{main,config}.py`、`backend/pyproject.toml`、相关迁移测试；新增 `backend/tests/test_media_*.py`。

- [x] 增加并执行 provider 契约、提交未知状态、存储路径/配额、真实图片排版、固定分镜测试；不将缺少完整执行记录的历史红灯步骤计为验收证据。
- [x] 实现独立三表（作品/步骤/素材），同门店外键与索引，追加冻结 Alembic 迁移；复用现有鉴权与门店作用域，媒体操作单独保留长期幂等记录。
- [x] 实现模型请求、结果下载，限制协议/地址/体积；提交状态先落库，远端 ID 落库后恢复轮询，禁止不确定提交自动重试。
- [x] 实现素材检测、3:4 宣传图/9:16 封面、20 秒视频，所有 FFmpeg 命令使用参数数组、超时、线程数和本地协议限制。
- [x] 实现媒体 API 与单并发进程、数据库锁/恢复、调用次数预算，媒体未配置时状态页可读取，原启动不依赖凭据。
- [x] 测试租户隔离、CSRF、幂等、上传边界、调用上限、重排版复用结果、Worker 重启恢复；依赖真实 PG 的测试沿用现有测试数据库中的随机 schema fixture。

## Task 2：与现有样式一致的内容创作页

**Files:** 新增 `frontend/src/pages/MediaPage.tsx`、`frontend/src/media.ts`、`frontend/src/media.test.mjs`；修改 `frontend/src/{App,api,types}.tsx/ts` 和 `frontend/src/styles.css`。

- [x] 给现有请求函数补充可选 FormData/稳定幂等键/AbortSignal 支持，先写测试验证 JSON 请求行为不变、上传不设置 JSON Content-Type、重试复用同一键。
- [x] 页面使用现有 `page-heading`、`tabs`、`button`、`Badge`、`ErrorBox`、`EmptyState`、`Loading`，新增 CSS 限定 `.media-*`，沿用奶油白背景/绿色/字体/圆角。
- [x] 增加第四个导航入口“内容创作”；页面内部两标签、一套模板、素材上传标签/移除、套餐文案带入、生成进度/恢复、作品预览下载与文案修改重渲染。
- [x] 轮询在卸载时取消，不因媒体失败改变现有经营数据；创建任务响应丢失时保留操作键，允许查询同一操作结果。
- [x] 执行 `node --test src/api.test.mjs src/media.test.mjs src/lib/*.test.mjs` 和 `npm run build`。

## Task 3：部署与资料同步

**Files:** 修改 `Dockerfile`、`backend/Dockerfile`、`deploy/modelscope/bootstrap.py`、`deploy/modelscope/database_archive.py`、`deploy/modelscope/supervisord.conf`、`.env.example`、`README.md`、`docs/README.md`、`项目文件清单.md`；新增 `deploy/modelscope/media_runtime.py`、`backend/tests/test_media_deployment.py`、`docs/media-creation.md`。

- [x] 镜像定义增加 FFmpeg/中文字体；媒体目录独立持久化，由应用账号拥有；以单独 supervisor 进程启动媒体 Worker，启动失败不关闭经营服务。实际镜像构建/运行尚未验收。
- [x] 文档说明启用开关、服务商密钥/基址、持久目录、日调用和存储上限、本地依赖、故障恢复、真实生成验收。
- [x] 更新新增和改动文件说明；将设计与实施文档加入文档索引，最终以收尾核对为准。

## Task 4：整体 Review 与验收

- [x] 执行后端完整测试、前端测试和生产构建；记录跳过项、失败项及实际原因，不把未运行的 PG/真实模型测试计为通过。
- [x] 运行真实 FFmpeg/Pillow 小样，检查时长/编码/尺寸/文字和封面；复用现有宿主环境与应用容器，不调用付费模型。
- [x] 独立审查先核对规格，再核对代码质量/隔离/恢复/部署，修复重要问题后重新验证。
- [x] 文件清单与最终代码核对，说明已验证范围及需部署配置的变量。没有真实调用时不声称供应商联调已通过。

## 实际验证记录

- 前端：`node --test src/api.test.mjs src/media.test.mjs src/lib/*.test.mjs`，12 通过；生产构建通过。
- 浏览器：`node frontend/scripts/media-browser-smoke.cjs`，使用合成 API，9 项通过；桌面 1366 px 与手机 390 px 无横向溢出，卡片沿用原奶油白/绿色样式；截图与报告位于 `docs/qa/media/`。覆盖经营接口故障隔离、套餐文案带入、网络中断后刷新复用幂等键、本地重排版、卸载旧请求不清除新提交、会话失效保留待确认操作、旧列表响应不覆盖新作品、上传标签、未配置模型仍可实拍剪辑、未知提交和禁用状态。
- 发现并复现了旧页面异步响应清除新页面恢复键的问题，新增浏览器回归先失败、修复后通过。
- 后端全量测试使用现有 `.venv` 和 `zaozhanggui-test-db`（55432），每项测试创建并清理随机 schema：343 通过、9 失败、1 跳过。6 项失败来自同时开发的聊天功能（消息幂等返回和子任务数量断言）；另 3 项是迁移测试表清单未包含聊天模块新增的 5 张表，已同步清单并单独复核。媒体测试没有失败。全量测试不计为全部通过。
- 清单同步后执行 `test_media_*.py` 与 `test_migrations.py`：86 通过、1 跳过（116.62 秒）；上述 3 项迁移断言已通过。完整测试未再重跑，聊天功能的 6 项失败仍为待处理记录。
- 宿主机没有 FFmpeg/ffprobe，因此 pytest 中直接调用宿主 FFmpeg 的 1 项测试跳过；另用现有宿主 Pillow 与既有应用容器 FFmpeg 执行当前 `render.py` 的真实命令，不新建环境、不重建镜像、不调用模型。宣传图 900×1200、封面 720×1280；实拍单镜头和十镜头混合素材两例均为 720×1280、H.264、静音、30fps、600 帧，时长分别 20.000/20.002 秒；第 539 帧无片尾提示，第 540–599 帧有提示。证据见 `docs/qa/media/media-render-report.json`。此验证不等同于新镜像或魔搭完整运行验收。
- 后端、前端、部署的独立规格审查与代码质量审查已完成，最后一轮没有剩余已确认的 P1/P2。已修复提交恢复/列表时序、AI 标签与镜头顺序、精确帧数、跨片段片尾提示、文案预检、容量预留、Base64 落盘不确定状态、重试可用性，以及跨进程配额锁阻塞状态/上传的问题。
- 配额锁通过真实子进程持锁测试，验证繁忙时状态、容量预检和上传及时返回。媒体状态检查先释放认证数据库连接。
- 遵照用户约束，测试复用已有环境与测试数据库；临时额外测试数据库容器已停止并移除，不再使用。
- 用户再次明确魔搭部署约束：同项目、同一根 Dockerfile、同创空间和 7860，媒体 Worker 是同容器 Supervisor 子进程，Compose 服务数保持为 1。本轮镜像构建请求被用户取消，尚未进行新镜像运行验收。
- 真实供应商接口、计费和生成质量未测试；魔搭云端未验收。无真实密钥调用、无付费生成。
