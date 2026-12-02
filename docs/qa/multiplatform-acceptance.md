# 三平台 Mock 落库与融合验收

日期：2026-11-17；范围：抖音生活服务、美团餐饮到店、淘宝闪购餐饮到店。这里的淘宝业务为到店团券，不是淘宝普通电商或外卖订单。

## 已验证行为

- 合成 API 响应经连接器和业务 Worker 写入 PostgreSQL；页面读取持久化商品、日报及证据，默认 `ALL + MOCK`，可按平台筛选。
- 美团保存商品和可用的验券观察；淘宝保存三条商品与三条脱敏账单。淘宝账单保存在 `DailyReport.evidence.bills`，同步批次记录账单覆盖；商品失败但账单成功仍保留账单和部分交付日报。
- 淘宝账单金额单位未确认，只按原值展示，不生成支付、核销或退款事实。缺失指标为不可用／null；融合指标标记部分覆盖，不把缺失数据补零。
- 三平台同步任务独立；重复同步去重，融合只取各当前来源同模式、同日最新修订。Mock 与 Live 不混合。
- 整体容器启动恢复当前 Mock 样例，运行中修改有效；旧来源留作历史。单独重启 API／Worker 不触发恢复；Live 来源与真实事实在初始化重置路径中保留。

## 验证证据

| 检查 | 结果与记录 |
| --- | --- |
| 后端全量回归（新增最后一个边界场景前） | `pytest backend/tests -o addopts= -q --tb=short`：270 passed，5 条 SQLAlchemy deprecation warning。 |
| 最后修复后的 PostgreSQL 与淘宝回归 | `pytest backend/tests/test_multiplatform_runtime.py backend/tests/test_taobao_shangou.py -o addopts= -q --tb=short`：30 passed，含 7 个真实 PG 集成场景；同样 5 条 warning。 |
| 前端构建 | `npm --prefix frontend run build`：成功。 |
| 前端回归 | 在 frontend 运行 `node --test src/lib/platform.test.mjs src/components/EvidenceDrawer.test.mjs src/lib/money.test.mjs src/api.test.mjs`：11 passed。 |
| 原抖音完整流程 | [browser-smoke-report.json](browser-smoke-report.json)：登录、正常日报 316／6／214、证据、同步、套餐测算、39 元阻断／40 元确认导出、Live 阻断、桌面／手机布局及网络检查通过。使用独立 7861 服务与 QA 数据库。 |
| 最新运行容器浏览器验收 | [multiplatform-browser-report.json](multiplatform-browser-report.json)：8 组检查通过；默认融合、三平台证据和筛选、淘宝三条账单、全部同步、Live 隔离、手机布局、管理员只读健康页；无非预期浏览器／API 错误。桌面宽 1440、手机宽 390，无页面横向溢出。 |
| 独立空卷容器 | [container-multiplatform-report.json](container-multiplatform-report.json)：首次迁移至 `0003_multiplatform`，当前商品数抖音 2／美团 3／淘宝 3，淘宝账单 3；运行中修改重新查询可见；重启后恢复样例，当前来源均换新、历史来源由 3 增至 6。未删除容器／数据卷。 |
| 容器镜像 | `docker compose up -d --build` 成功；上述多平台页面验收使用本地 7860 容器，空卷／重启使用独立 7862 容器。 |

此记录仅覆盖上述三平台经营 Mock。同期内容创作变更的模型、媒体与部署验收由其专项记录说明。

## 尚未验证的范围

美团、淘宝的真实业务 API 调用仍未开放，不能仅填账号就认定 Live 可用；还需完成正式生产地址、签名／令牌、商家授权、权限、限流和业务口径联调。美团撤销核销、全量支付及退款口径，淘宝全量支付／核销／售后口径仍有能力缺口。两平台套餐成本测算暂不开启。魔搭云端部署和官方平台验收均未由本次本地测试证明。
