# 小灶 Agent 对话实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 在现有单容器应用中提供持久化小灶对话，以受控业务工具执行老板任务，并支持管理员配置模型及规则兜底。

**Architecture:** 对话 API 保存消息和 agent_turn 任务，现有 Worker 串行执行有预算的模型／工具循环。所有经营工具复用业务服务；异步子任务保存后释放父任务执行槽，恢复时检查原任务。模型配置版本化加密保存，单次完整响应硬截止 10 秒；规则执行与模型执行共用作用域、确认、账本及预算。

**Tech Stack:** FastAPI、SQLAlchemy、Alembic、PostgreSQL、httpx、cryptography、React、TypeScript、Vite；现有 Python、Docker 和 PostgreSQL。

依据：`docs/superpowers/specs/2026-11-17-xiaozao-agent-chat-design.md`。用户已授权实施；复用现有容器和数据库。当前不是 Git 仓库，不创建 worktree 或提交。媒体功能由另一窗口开发，本轮不注册媒体工具，也不清理其资源。

## 固定接口与模块边界

- `backend/app/chat/models.py`：会话、消息／轮次、确认操作、模型配置版本映射。
- `backend/app/chat/router.py`：老板会话与操作确认、管理员模型配置接口。
- `backend/app/chat/service.py`：作用域、发送幂等、会话串行、配置快照、确认验证。
- `backend/app/chat/tools.py`：显式工具注册表及既有业务服务调用。
- `backend/app/chat/runner.py`：Worker 执行、账本、子任务等待、模型与规则分支。
- `backend/app/chat/provider.py`：OpenAI 兼容协议、URL 校验、关闭思考能力、硬超时。
- `backend/app/chat/rules.py`：中文否定／询问优先识别、候选与待填字段上下文。
- `backend/alembic/versions/0005_xiaozao_chat.py`：追加在媒体 0004 后的冻结迁移。
- `frontend/src/chat.ts`、`frontend/src/pages/ChatPage.tsx`、`frontend/src/pages/ModelConfigPanel.tsx`、`frontend/src/chat.css`：类型、对话页、管理员配置页和局部样式。

接口使用现有登录与 CSRF；错误沿用 `{detail:{code,message}}`。

```text
GET/POST /api/v1/chat/conversations
GET /api/v1/chat/conversations/{id}
POST /api/v1/chat/conversations/{id}/messages
POST /api/v1/chat/actions/{id}/confirm
GET /api/v1/chat/status
GET/PUT /api/v1/admin/model-config
POST /api/v1/admin/model-config/test
```

会话创建体 `{title?:string}`；发送体 `{text,platform,mode}`，使用 Idempotency-Key。会话响应含 `id,title,created_at,updated_at`；详情包含 `messages`。消息含 `id,role,text,status,execution_mode,fallback_reason,platform,mode,task_id,cards,created_at`。卡片使用 `{type,title,data}`；type 包含 report/product/draft/tasks/action/choices/export。action 的 data 至少含 `action_id,summary,expires_at`。管理员接口返回非敏感字段与 `has_api_key,version,enabled,capabilities`；密钥空白保留，`clear_api_key` 显式清除；界面不持久化凭据。

## Task 1：后端闭环和安全边界

**Files:** 上述 `backend/app/chat/*`、迁移；最小修改 `models.py`、`config.py`、`main.py`、`runtime/queue.py`、`runtime/executor.py`、`pyproject.toml`。测试 `backend/tests/test_chat*.py`。

- [ ] 先写并运行失败测试：未授权／角色隔离、会话落库恢复、重复发送、单会话一轮、否定询问不写入、今天与演示日期不混淆。
- [ ] 添加冻结 DDL：会话归属老板与 tenant/store，消息次序与幂等唯一约束；待确认操作存对象／版本／来源／摘要／期限；模型版本加密凭据、显式停用覆盖环境初始配置。
- [ ] 实现查询、同步、套餐选择／成本资料、草稿生成、资料和草稿变更预览、确认和导出。未知工具／参数拒绝；多候选追问；明确金额仅在待填字段上下文使用。
- [ ] 先写失败测试证明确认卡重复点击、来源变化、旧版本、过期与跨作用域被正确处理，再实现持久化确认流程。
- [ ] 扩展 Worker 显式 agent_turn 分发；未知 task_type 不再落入同步。子任务保存 ID 后父任务释放槽位，恢复读取原 ID，不重复入队。
- [ ] 实现真实工具循环、6 次模型请求／12 次工具预算、累计用量和持久账本。模型失败前若已有业务动作，兜底只读原结果，不从头重放。
- [ ] 模型配置实现独立加密主密钥、地址访问限制、CSRF 和管理员权限；能力测试区分连接／工具／关闭思考。未验证关闭能力不得启用。硬截止包括完整响应和协议解析，迟到响应不可执行工具。
- [ ] 运行实际 PostgreSQL 隔离 schema 测试；fixture 从创建 schema 起用 finally 清理，禁止新容器／数据库。运行相关原业务回归。

测试示例（扩展为可运行测试，不能以伪模型替代真实供应商验收）：

```python
def test_question_does_not_sync(system):
    sessions, settings, client = system
    headers = owner(client)
    conversation = client.post('/api/v1/chat/conversations', json={}, headers=headers).json()
    response = client.post(f"/api/v1/chat/conversations/{conversation['id']}/messages",
        json={'text': '同步失败了吗', 'platform': 'ALL', 'mode': 'MOCK'}, headers=headers)
    assert response.status_code == 202
    drain(sessions, settings)
    # 对照发送前业务任务数，断言未新增 sync_store。
```

## Task 2：前端对话和配置

**Files:** 上述 `frontend/src/chat*`、两个新页面；小范围修改 `api.ts`、`types.ts`、`App.tsx`、`AdminStatusPage.tsx`，保留媒体入口和现有默认首页。

- [ ] 编写失败回归：聊天文本安全渲染、作用域标签、操作卡绑定 ID 与忙碌状态、密钥不回显、Enter 输入法组合不发送。
- [ ] 增加“对话小灶”导航；会话历史／新建、消息轮询、刷新恢复、底部多行输入、真实排队／执行／终态、实际模式与降级提示。
- [ ] 渲染业务卡、明确确认按钮、对象选择卡；业务链接定位对应日报／草稿。发送重试保留原幂等键，不因刷新重发。
- [ ] 管理员新增模型配置表单，能力分项展示，固定关闭思考与 10 秒策略；保存后清空输入 Key，不写 localStorage。老板不显示配置表单。
- [ ] `npm run build`；运行新增回归和既有前端测试，修复所有失败。

## Task 3：独立审查与集成验收

**Files:** `docs/qa/xiaozao-acceptance.md`、必要验收脚本／结果；设计文档、README、docs 索引及 `项目文件清单.md`。

- [ ] 首先独立规格审查，再代码质量审查；修复并复核权限、超时、账本与确认相关问题。
- [ ] 复用现有 app 容器集成本地页面；迁移链推进至 0005、更新 readiness；保留单镜像／单 Compose／7860。
- [ ] 验收经营查询、日期差异、平台范围、同步逐平台实际终态、重名套餐、38/22/45% 算价、确认／导出、刷新恢复及管理员配置隔离。
- [ ] 记录无实际供应商凭据时的限制；真实模型连续 Agent 对话只能在实际调用后记为通过。
- [ ] 更新文件清单、文档状态和实际命令／测试结果，交付可打开页面与准确的已验证范围。
