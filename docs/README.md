# 灶掌柜开发文档索引

当前实现为三平台餐饮到店 Mock MVP：抖音生活服务、美团餐饮到店、淘宝闪购餐饮到店。API 响应经 Worker 解析落库，页面默认全店融合、允许按平台及 Mock/Live 查看。套餐测算及草稿确认导出沿用抖音单 SKU 范围；各平台指标按真实接口能力标注覆盖，Mock 通过不表示官方 Live 联调通过。

| 阅读顺序 | 文档 | 作用 |
| --- | --- | --- |
| 1 | [MVP 产品需求与架构设计 v2.0](../灶掌柜-MVP产品需求与架构设计-抖音单平台-v2.0.md) | 业务范围、权限、Mock/Live、指标与验收 |
| 2 | [魔搭部署方案 v1.0](灶掌柜-魔搭部署方案-v1.0.md) | 前端/API/Worker/PostgreSQL 一体部署、持久化、备份及后续拆分 |
| 3 | [数据库表设计 v1.0](灶掌柜-数据库表设计-v1.0.md) | 字段字典、范围外键、索引、事务和旧表迁移 |
| 4 | [抖音接口契约与样例](contracts/douyin/README.md) | 官方字段裁剪、fixtures、场景及精确预期 |
| 5 | [魔搭官方资料快照](references/modelscope/2026-11-17/manifest.json) | 本次部署设计的公开来源与哈希 |
| 6 | [多平台融合设计](superpowers/specs/2026-11-17-multiplatform-fusion-design.md) | 默认 ALL、指标口径、数据隔离、套餐映射及阶段边界 |
| 7 | [美团到店契约](contracts/meituan/README.md) | 餐饮团购商品与验券、官方快照及 Mock 约束 |
| 8 | [淘宝闪购到店契约](contracts/taobao-shangou/README.md) | 到店 API 官方字段、合成响应和能力边界 |
| 9 | [多平台基础实施计划](superpowers/plans/2026-11-17-multiplatform-foundation.md) | P0/P1 任务与验证记录，P2–P5 后续接线 |
| 10 | [多平台运行时实施计划](superpowers/plans/2026-11-17-multiplatform-runtime.md) | 三平台数据库、任务、重启恢复 Mock、融合查询及页面接线 |
| 11 | [内容创作使用说明](media-creation.md) | openai-next 图片/视频配置、实拍成片、持久化与失败恢复 |
| 12 | [内容创作设计](superpowers/specs/2026-11-17-media-creation-design.md) | 首版模板、模型边界、独立任务与 UI 约定 |
| 13 | [内容创作实施计划](superpowers/plans/2026-11-17-media-creation.md) | 具体任务、整体审查和实际验证记录 |
| 14 | [三平台 Mock 验收记录](qa/multiplatform-acceptance.md) | PostgreSQL 落库、融合页面、空卷与重启实测结果及尚未验收范围 |
| 15 | [项目功能实现与验收状态](../项目功能实现与验收状态.md) | 汇总已实现能力、现有验证、待验收事项与后续扩展方向 |

两份 v1.0 文档是 v2.0 的技术补充：免费资源的定时能力、导出的 POST/GET 语义和任务状态存储映射，以补充文件中的明确说明为准；不改原始文件，不扩大业务 MVP。

当前部署决策按用户要求固定为：一个魔搭 Docker 镜像运行前端、API、Worker 和 PostgreSQL，数据存于 `/mnt/workspace`。根目录已有 Dockerfile 与 compose 运行文件；本地容器验收和魔搭实测分别记录，不能相互替代。

单容器启动器每次启动只重置当前 Mock 连接为正常样例来源，运行期间编辑有效；当前 Live 来源和真实事实保留。旧来源历史不删除，也不参与当前融合。单独重启 API/Worker 不会触发重置，主动重演也可按平台建立新来源。

`superpowers/plans/2026-11-16-agent-framework-skeleton.md` 是早期骨架计划；抖音实施见 `superpowers/plans/2026-11-17-zaozhanggui-mvp.md`，多平台扩展见上方新计划。
