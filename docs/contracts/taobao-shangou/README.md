# 淘宝闪购餐饮到店只读 Mock 契约

更新：2026-11-17；平台 `TAOBAO_SHANGOU_INSTORE`，契约 `2026-11-17.t1`。本业务是餐饮到店团券，官方接口仍使用 `eleme.coupon*` 名称，与外卖订单、普通淘宝 TOP 电商分开。

## 官方依据与证据

- [餐饮到店团购方案](https://open.shop.ele.me/base/documents/couponsolutin)、[商家到店接入说明](https://open.shop.ele.me/base/documents/merchantcouponlogin)。这两个已保存 HTML 是前端外壳，不能作为字段依据。
- 官方门户的 `documents.js` 与 `apiList.js` 明确调用 `DocGenerationService.getFirstDirectory`、`AssistantService.getServiceApiInfoByClassName`；已通过 `https://open.shop.ele.me/api/invoke` 的公开文档服务保存完整字段正文。
- [原始资料和 SHA-256 清单](../../references/taobao-shangou/2026-11-17/manifest.json)列出请求、来源与哈希；[official-fields.json](official-fields.json)是从原始正文导出的字段路径、类型、必选性、说明和示例，不是自行设计的上游协议。
- 官方目录证实 `eleme.couponProduct` 为到店商品、`couponFulfill` 为到店核销、`couponBill` 为到店账单、`couponShop` 为到店店铺。原先定位的目录 ID `70054d057dd64b68bf23bba7abdf09a3` 实际为外卖订单查询，已保存实际响应，未用于此适配器。

## 已实现的只读请求

| 官方方法 | 参数、响应与边界 |
| --- | --- |
| `eleme.couponProduct.queryCouponItemByPage` | `params.request`：`shopId: Long`、`pageIndex: Integer` 从 1 开始、`pageSize: Integer` 最大 100；可选过滤字段有官方定义，本 Mock 为避免静默忽略而暂不支持。`result`：`total`、`couponItemList`。 |
| `eleme.couponBill.pageQueryInStoreBill` | `params.pageQuery`：`shopId`、`beginBillDate`、`endBillDate`（毫秒时间戳）、`page {pageNo,pageSize}`；页码从 1 开始，官方未给账单 pageSize 最大值，Mock 自限 100。`result`：`count`、`values`。 |

Mock 使用 POST、方法标识和官方 `params` 结构。方法标识不是独立 HTTP URL；未实现签名、令牌、真实调用与重试，因此 `is_mock=True`、`live_ready=False`。不能把公开文档查询服务当成生产业务 API。正式接入须另行核对生产地址、签名、授权、配额、错误码和分页稳定性。

商品字段：`itemId` 是平台商品 ID；`itemName` 是名称；`salePrice`、`originalPrice` 明确为元；`status` 为 `ONLINE/OFFLINE`；`itemType` 为 `GROUP_BUY/CASH_VOUCHER`。菜品 `packageGroups` 保留 `groupName`、`groupRule {canPickRepeat,totalItemNum,pickNum}`、`groupItems {name,num,numUnit,price,dishAttribute}`。选择组不摊平为固定套餐，也不发明 SKU。统一输出 `platform_product_id/title/price_fen/menu/pricing_supported`，`salePrice` 用 Decimal 精确转分，缺失或非整分价格留 null；所有商品仍需商家确认菜品、数量与成本后才能测算毛利。

账单字段：`orderSubType` 仅确认 `IN_STORE_TICKET_SETTLE`（结算）、`IN_STORE_TICKET_REFUND`（退结算）；保留消费／退款／撤销时间和 `useTransId` 作为观察。`salePrice/settleAmount/buyerAmount` 的账单字段说明没有明确单位，因此只保留十进制字符串 `*_raw` 与 `amount_unit=UNCONFIRMED`，不生成 `*_fen`。账期查询不等于支付日或消费日全量查询。正常 fixture 包含跨日消费和退结算，专门防止把三条账单误认成三个当日支付订单。

## 已研究、未启用的能力

`couponProduct.queryCouponItemDetail`、`couponShop.getShop`、`couponBill.pageQueryInStoreSummaryInfo` 和 `couponFulfill.query` 的参数、响应也已存档，但未用于 Mock 拉取。`couponFulfill.query` 接收单个 `ticketCode`、`requestId`、`shopId`，不能据此构造全店完整核销列表。

输出中 `orders/verifications/after_sales` 留空，覆盖均为 `UNAVAILABLE`；核销 `count_quality=UNAVAILABLE`。独立 `bills` 覆盖始终为 `PARTIAL`，仅代表完整分页的账期观察，不升级成统一经营口径。空店商品成功返回 `COMPLETE` 和空列表；空账单不会伪造“当日支付或核销为 0”。全量支付、完整核销、消费者退款成功日能力仍未确认。

## Fixture 与执行约束

[manifest.json](manifest.json)规定账号、独立到店门店 ID、经营日、带时区的 as_of 和版本；[fixtures/normal.json](fixtures/normal.json)、[fixtures/empty-store.json](fixtures/empty-store.json)均显式 `synthetic=true`。数据是按官方结构合成的测试数据，不是抓取商户数据或真实平台响应。正常案例商品和账单各两页，Mock 使用小页便于验证完整性。

每次同步单独计算请求预算和期限；非法／缺失 total、count、列表、空中间页、重复商品 ID、非只读方法、未知参数、错误门店绑定会明确失败。白名单归一化阻止未知字段和上游消息外泄；不保存 `ticketCode`、核销账号或备注。券码摘要使用平台、账号、门店和券码共同 SHA-256 生成，防止跨来源串联，输出可重复但不能直接兑券。

验证：`python -m pytest backend/tests/test_taobao_shangou.py -q`。测试覆盖官方结构分页、空店口径、套餐分组、价格、订单／售后缺口、绑定与脱敏、错误响应、未知或错误类型状态、预算、期限和 wrapper transport。

## 运行时落库与页面

已接统一平台注册表与 Worker。商品存为平台商品，脱敏账单存入日报 `evidence.bills`，同步批次单独记录账单覆盖；即使商品接口失败，成功获得的账单仍生成部分交付日报。页面默认参与多平台来源展示，并可在淘宝证据的“到店账单”标签查看原值金额和单位限制。默认融合不将账单转换为支付或核销合计。实际 PostgreSQL、浏览器及容器重启结果见 [验收记录](../../qa/multiplatform-acceptance.md)。
