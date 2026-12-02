# 灶掌柜 · 多平台餐饮到店 MVP

一个 Docker 镜像包含 React 操作页面、FastAPI、独立 Worker 与 PostgreSQL 15，统一入口为 `7860`。抖音生活服务、美团餐饮到店、淘宝闪购餐饮到店的合成 API 响应经连接器和 Worker 落入 PostgreSQL，默认融合展示，也可按平台查看。套餐成本、定价建议、草稿确认与导出目前仅支持已确认单 SKU 的抖音套餐。当前不向平台发布商品，不修改真实价格，不自动产生交易。

原始需求和架构文档保持不动；实施边界以 [实施评审与接口约定](docs/灶掌柜-实施评审与接口约定-2026-11-17.md) 和 [执行计划](docs/superpowers/plans/2026-11-17-zaozhanggui-mvp.md) 为准。代码、Mock 验收、容器验收、魔搭实测与官方 Live 联调分别记录，运行了 Mock 不代表已通过官方接入。

## 本地启动

多平台页面默认 **全部平台 + 模拟数据**，真实与模拟模式独立统计。范围、能力缺口见 [融合设计](docs/superpowers/specs/2026-11-17-multiplatform-fusion-design.md)、[基础实施计划](docs/superpowers/plans/2026-11-17-multiplatform-foundation.md) 与 [运行时实施计划](docs/superpowers/plans/2026-11-17-multiplatform-runtime.md)。美团的套餐/验券和淘宝的到店商品接口不能等同于抖音的完整支付订单接口；缺失指标返回不可用，融合值标明实际覆盖平台。

开发机器需要 Docker Desktop 的 Linux Engine。最终访问网页的用户只需要浏览器。

```powershell
Copy-Item .env.example .env
```

用编辑器打开 `.env`，填写独立的 `SESSION_SECRET`（至少 32 字符）和 `POSTGRES_PASSWORD`（至少 16 字符）。本地演示账号为 `owner / owner123` 和 `admin / admin123`；正式环境通过部署变量设置两组账号密码，不限制账号密码长度。不要把正式密码粘贴到对话、命令行参数或前端代码。保留本地 `APP_ENV=development`、`APP_PUBLIC_ORIGIN=http://localhost:7860`；生产 HTTPS 配置见下文。

```powershell
docker compose up --build -d
docker compose logs -f app
```

浏览器打开 <http://localhost:7860>，老板登录后进入经营工作台，管理员登录后进入只读运行状态页。`/health/live` 检查 Web 进程，`/health/ready` 检查数据库、迁移和 Worker 心跳；启动期间 ready 返回 503 是正常的，持续不就绪请查看日志。

首次空库依次完成目录检查、数据库初始化、加锁迁移、Owner/Admin 初始化与三平台 Mock 同步任务入队，再启动 API、Worker。初始业务数据通过 Worker、连接器及规则计算，不将预期结果直接写成报表。页面在初始同步完成前显示待处理状态。

### 操作案例

1. 在商家连接页选择平台，登记商家别名与账号标识。登记表示本地记录，不表示已获得平台授权。
2. 保持 **Mock**，查看固定业务日期与模拟数据标识；需要重演时选择正常经营或空店场景。重演创建新数据源，旧任务和草稿保留在历史。
3. 在经营日报页同步全部或单个平台，并查看各自进度和来源。抖音正常样例为支付销售 **316 元**、有效核销 **3 张 / 214 元**、成功售后 **2 单**。融合支付仍为已覆盖平台的 **316 元 / 部分覆盖**，不能理解为三个平台的完整销售总额；美团仅贡献已观察的核销券数，淘宝尚不提供这些经营指标。退款金额不在当前指标范围，不能当作 0 元。
4. 在套餐页检查模拟老板输入：当前售价 **38 元**、食材及包装合计成本 **22 元**、目标毛利率 **45%**。建议价应为 **40 元**；编辑资料后重新计算，旧确认失效。
5. 检查草稿、修改、确认并导出 UTF-8 Markdown。导出为内部人工上架材料，当前没有对抖音平台执行发布。

`DEMO_ONLY=true` 会明确阻止切入 Live。真实模式需要官方凭据、商家授权及接口能力验证；当前缺少官方联调证据时按钮会给出阻塞原因，不会静默改回 Mock。默认模板解释不调用模型、不消耗模型 Token。

### 内容创作与智能客服

“内容创作 → 一键生图”内置封面工作室，可选择平台尺寸、模板与字体，上传菜品图、背景图、参考图并下载 PNG。封面排版和参考图主色、明暗分析在浏览器本地完成。“自动成片”可上传参考 MP4 与本店真实素材，按菜品展示、人物口播或探店促销剪辑，选择原声、已获授权的参考音轨或静音，并调整镜头与字幕。它不生成新的视频画面，也不直接替换参考片中的人物或产品。

商家可分别配置自己的画面分析、语音识别、剪辑规划与客服模型，密钥按门店加密保存，费用由商家所填服务商账户结算。基础剪辑不要求模型密钥。智能客服具备三平台模拟会话、人工接管与客户记忆；目前尚未读取或回复真实平台消息。功能范围、配置和升级步骤见 [封面、剪辑与智能客服集成说明](docs/merchant-creative-suite.md)，原媒体管理说明见 [内容创作使用说明](docs/media-creation.md)。

### 停止与保留数据

```powershell
docker compose down
docker compose up -d
```

本地 Compose 使用两个命名卷：`zaozhanggui_workspace` 保存 `/mnt/workspace`，`zaozhanggui_postgres` 保存 `/var/lib/postgresql/15/data`。`docker compose down` 不删除命名卷，`down -v` 会删除数据。升级前须核对原数据库实际位置并备份；新增卷不会自动搬迁旧数据。魔搭的数据库保存边界见下一节。

**单容器服务每次启动会为当前 Mock 连接创建新的正常样例来源**，Worker 重新同步落库；运行期间编辑立即生效，直到下一次服务启动或页面重演。旧来源的事实、编辑、草稿和任务作为历史保留，不混入当前视图。当前为 Live 的连接及真实落库数据不刷新。API/Worker 单独重启不重置数据，统一启动器只执行一次初始化；本地分进程重演可执行 `python -m app.services.bootstrap --reset-mock`。不要为重新演示删除卷。非空且损坏或主版本不符的 PGDATA 会阻止启动，不会被自动清空。

更改 `POSTGRES_PASSWORD` 不会修改已有数据库角色密码；必须执行显式凭据轮换，再同步配置。更新 `BOOTSTRAP_OWNER_PASSWORD` 或 `BOOTSTRAP_ADMIN_PASSWORD` 后重启，会更新对应账号的密码哈希，不会改变 Owner 门店或业务数据，也不会自动提升其他账号权限。

## 魔搭 Docker 创空间

选择 Docker 创空间，将项目上传到空间代码目录，让平台使用根 `Dockerfile` 构建。可以使用网页上传，不强制安装 Git。平台构建不需要数据库、模型 Key 或真实商家凭据；真实密钥通过空间设置里的运行时变量注入。

设置 `.env.example` 对应的变量，至少包括：

| 变量 | 魔搭配置 |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_PUBLIC_ORIGIN` | 实际应用的 HTTPS 源地址，不含路径 |
| `SESSION_SECRET` | 新生成的独立随机值，至少 32 字符 |
| `DATABASE_MODE` | `embedded` |
| `PGDATA` | `/var/lib/postgresql/15/data`，容器本地目录 |
| `POSTGRES_DB`、`POSTGRES_USER` | 应用专用小写名称，例如 `zaozhanggui` |
| `POSTGRES_PASSWORD` | 独立密码，至少 16 字符 |
| `BOOTSTRAP_OWNER_LOGIN`、`BOOTSTRAP_OWNER_PASSWORD` | 首次空库的老板账号及独立密码 |
| `BOOTSTRAP_ADMIN_LOGIN`、`BOOTSTRAP_ADMIN_PASSWORD` | 平台管理员账号及独立密码 |
| `DEMO_ONLY`、`MOCK_ENABLED` | 当前均为 `true` |

embedded 模式不设置 `DATABASE_URL`，启动器会正确编码密码并生成回环地址连接串。应用监听 `0.0.0.0:7860`；PostgreSQL 只监听 `127.0.0.1:5432`；不占用平台的 `8080`，不公开数据库或 supervisor 管理端口。

平台环境变量改动后需重启。生产 Cookie 使用 `SameSite=None; Secure`，前端也通过 `X-ZZG-Ctx` 传递会话以适配 iframe 的 Cookie 限制。响应 CSP 允许魔搭页面嵌入，不设置 `X-Frame-Options: DENY`。必须从实际 HTTPS 应用入口验证登录、刷新与退出。

魔搭 `/mnt/workspace` 对象挂载不能满足 PostgreSQL 的权限要求；其中的 `PGDATA` 会被启动器改回本地目录。容器重建后内置数据库不能保证保留，账号会按环境变量在空库中初始化。媒体默认使用 `/mnt/workspace/zaozhanggui/media`，挂载不可写时会退到 `/app/media-local`，日志会提示重建丢失风险。正式对外运行建议使用外部持久化数据库，并分别备份数据库、媒体和加密主密钥。设置外部连接地址前必须先备份恢复原数据，配置变更不会搬迁数据。

**魔搭云端尚未验收。** 上传后必须验证平台构建、实际域名登录与 CSRF、页面刷新、中文下载、任务轮询、持久卷权限与重启恢复。免费空间可能休眠，08:30 调度只在运行期间按时执行，唤醒后补跑最近一个应交付日报。平台改名、转移或删除可能影响持久卷；能重新造 Mock 样例不等于业务数据备份。

完整平台依据与验收表见 [魔搭部署方案](docs/灶掌柜-魔搭部署方案-v1.0.md)。该方案中的“待实现”描述保留为设计历史，实际完成状态以执行计划与验证记录为准。

## 备份、恢复与后续外置数据库

纯 Mock 演示不要求独立灾备；需要保留编辑与任务历史时，可在运行容器内按需生成 `pg_dump` 归档：

```powershell
docker compose exec app /app/deploy/modelscope/db-backup.sh
```

默认写入 `/mnt/workspace/zaozhanggui/backups/`；归档权限为 0600，不覆盖同名文件。请将需要保留的归档导出到本地或独立存储；同卷归档不能防止卷丢失。当前未实现业务部署的每日备份保留策略，不能承诺 RPO/RTO。

数据库归档不包含内容创作的媒体文件；保留作品时另行备份 `MEDIA_STORAGE_DIR`，并保持文件与数据库一致。

恢复是管理员维护操作，只允许目标 public schema 为空。先停止 API、Worker、媒体 Worker，准备独立空目标库，并将归档放入容器。恢复工具拒绝覆盖已有表，不执行 drop、truncate 或自动清库。

```powershell
docker compose exec app supervisorctl -c /app/deploy/modelscope/supervisord.conf stop api worker media-worker
docker compose exec app /app/deploy/modelscope/db-restore.sh /mnt/workspace/zaozhanggui/backups/归档名.dump --confirm-empty-target
```

已经初始化的当前应用库不是空目标，第二条会被拒绝。灾备或数据库拆分时应在维护窗口配置独立空目标库后恢复，校验 Alembic 版本、关键表行数、金额和草稿关系，再重启业务。备份/恢复演练与云端备份导出仍需单独验收。

后续把数据库拆出去时保持 PostgreSQL 15 和现有表结构，停写后备份恢复到独立库，设置 `DATABASE_MODE=external` 与 `DATABASE_URL`，按数据库要求加入 TLS 参数。external 模式不启动 PostgreSQL、不触碰 PGDATA；仅改连接地址不会自动搬迁历史数据。

## 本地开发与验证

```powershell
.\.venv\Scripts\python.exe -m pip install -e "backend[test]"
.\.venv\Scripts\python.exe -m pytest backend/tests -q
```

前端依赖与构建：

```powershell
npm --prefix frontend ci
npm --prefix frontend run build
```

后端集成测试需要独立测试库，禁止使用真实业务库或正在演示的库。模型凭据、抖音 Secret、数据库密码与真实数据不进入前端、镜像、仓库或日志。
