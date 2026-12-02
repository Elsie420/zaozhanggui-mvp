# 美团餐饮到店团购：接口依据与 Mock 契约

更新：2026-11-17。平台标识 `MEITUAN_CATERING`，`businessId=1`。入口：[美团餐饮开放平台](https://developer.meituan.com/isv/daocan)。不使用美团外卖 businessId=2 或非餐饮到店综合能力替代。

## 已保存的官方依据

下列四项公开文档以官方 `api/v1/doc/content?docKey=...` JSON 保存于 `docs/references/meituan/2026-11-17/`，来源、文件哈希见同目录 manifest。样例字段来自这些文档，业务值均重新合成。

| 文档与 docKey | 正式 API 路径 | 本期用途 |
| --- | --- | --- |
| [门店套餐状态查询](https://developer.meituan.com/docs/api/tuangou-ng-coupon-querySetMealListV1) | `/tuangou/ng/coupon/querySetMealListV1` | 商品列表及菜单结构 |
| [按日期查询验券历史](https://developer.meituan.com/docs/api/tuangou-coupon-queryListByDate) | `/tuangou/coupon/queryListByDate` | 当日验券观察记录 |
| [查询交易结算明细](https://developer.meituan.com/docs/api/tuangou-coupon-queryTradeDetail) | `/tuangou/coupon/queryTradeDetail` | 研究依据；单券查询，不作为全量订单列表 |
| [查询券交易价格信息](https://developer.meituan.com/docs/api/tuangou-ng-coupon-getCouponPriceInfo) | `/tuangou/ng/coupon/getCouponPriceInfo` | 研究依据；单券快照，不作为全量支付流水 |

正式主机为 `api-open-cater.meituan.com`。查询接口在官方示例中为 **POST、application/x-www-form-urlencoded**，业务参数放在 JSON 编码的 `biz` 中；公共参数包含 `developerId/businessId/appAuthToken/sign/timestamp/version/charset`。不能套抖音 GET，也不能混用旧外卖 `app_id/sig`。本轮 Mock 仅模拟只读路径，不实现真实签名或网络发送。

## 1. 套餐列表

业务参数：`offset` 从 0 开始，`limit` 最大 100；可选 `saleStatus/hideStatus/poiShowStatus`。售卖状态 0 已结束、1 售卖中、4 未开始；隐藏与门店内展示是独立维度。

响应外层 `code/msg/traceId/data`，成功码为 `OP_SUCCESS`。data 包含布尔 `hasMore` 与数组 `dealInfos`。不能把缺失列表当成空店；hasMore 必须显式为 false 才能确认结束。官方请求示例中的 limit=1000 与字段说明最大100冲突，工程按字段上限100校验，正式联调再验证。

字段：`dealId/dealTitle/dealPrice/dealValue/dealMenu/isVoucher/isHide/saleStatus` 等。`dealMenu` 是 JSON 字符串，常见结构为二维数组；type=0 是分组／说明、type=128 是菜品；`choiceType/choiceNum/choiceTotal` 描述几选几。

不把 dealId 伪造成 SKU ID；不把可选菜品自动算成固定成本。第一阶段只保存白名单商品资料、原状态和支持性说明。代金券和可变构成套餐不自动生成普通单 SKU 的定价草稿。

## 2. 验券历史

参数 `date` 为 YYYY-MM-DD、`offset` 从0开始、`limit` 为正整数，工程最大200，低于文档硬上限999；接口说明建议每页不超过200。响应 `data.couponCodes` 为数组，`data.total` 为总数。分页不得提前结束、超出总数或在翻页间改变总数却仍宣称完整。

字段语义：

- `couponStatusDesc`：未使用、已使用、已冻结、作弊已冻结、已退款。只有已使用观察可归为已核销；其余状态不能擅自推断退款成功日期或撤销事件。
- `couponCancelStatus`：1 可撤销、0 不可撤销，**不是已撤销标记**。
- `couponUseTime`：验券时间，按 Asia/Shanghai 解析；跨业务日记录不计入当日数量。
- `couponBuyPrice`：团购券购买价格；不当成与抖音同定义的有效核销金额。
- `isVerifyPay`：1 核销收尾款、2 非核销收尾款。涉及尾款、代金券等复杂场景须保留不支持说明。

可使用券码做来源内稳定去重，但持久化／证据中只保存绑定范围加券码的摘要，不保存可直接兑换的原码、验券账户或其他无关个人资料。同券在不同连接的数据不得串源。本轮仅 Mock，因此摘要用于非可兑换合成码；Live 是否用 HMAC 及密钥轮换另行验收。

第一阶段输出“观察到的当日已使用券数”，由于撤销覆盖未验收，融合质量最多 PARTIAL；有效核销金额 UNAVAILABLE。完整支付订单和退款成功售后接口尚未确证，相关能力关闭，返回 null 而非 0。

## 3. 结算与价格研究边界

`queryTradeDetail` 入参为单个 `couponCode`；`buyPrice` 是结算批发价、`couponBuyPrice` 是购买价、`due` 是商家预计应得。存在 orderId 不代表此接口覆盖所有支付订单。

`getCouponPriceInfo` 按 code 查询，包含 `salePrice/originalPrice/buyTime`；该接口金额字段与其他接口未必同单位，不能统一乘100或直接相加。两项目前不进入日报或默认融合合计。

## 4. Mock 与验收

目录内 fixtures 与 manifest 必须标记 synthetic。正常场景含多页套餐、已使用券、非已使用券；另有空店、业务错误、缺字段与未知状态测试。绑定 account/poi 是本地测试上下文，不杜撰一个官方 shops API，也不把本地 scope 参数塞入官方 biz。

请求白名单只有本期两项只读查询路径，虽然 HTTP 为 POST，但不得开放验券、撤销、发布或退款路径。失败、非法分页和超预算均返回明确不可用覆盖，不回退成成功空列表。

Mock 通过后仍不代表正式环境可用。真实接入必须补齐：应用准入、业务授权与门店绑定证据、签名和时钟、撤权、分页一致性、限流与超时、撤销状态覆盖、日期和金额定义验收。

## 5. 当前实现与验证

已落地 `backend/app/meituan/`、本目录的 manifest 与正常／空店 fixtures。`backend/tests/test_meituan.py` 验证契约解析、绑定、只读路径、分页、预算／时限、脱敏、同券冲突、异常字段及与抖音日报融合。全部验券记录均畸形或冲突且没有可靠观察时，数量为 UNAVAILABLE／null；合法空店为观察数量 0／PARTIAL，两者区分。

已通过统一平台注册表与 Worker 接入 PostgreSQL，保存商品、可用验券事实、批次、覆盖质量及日报；页面默认融合，也可单独筛选美团。简单菜单仍需商家确认组成和成本，本轮不自动打开套餐定价。连接器阶段记录见 [基础计划](../../superpowers/plans/2026-11-17-multiplatform-foundation.md)，运行集成与验收见 [落库计划](../../superpowers/plans/2026-11-17-multiplatform-runtime.md)。
