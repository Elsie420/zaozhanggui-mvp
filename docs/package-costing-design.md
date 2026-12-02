# 套餐成本核算

## Scope and Decisions

- Replace the primary package-draft screen with a store-owned costing workspace. Keep legacy platform-product drafts in a secondary view with their original calculation contract.
- A worksheet is independent of platform authorization and source mode. `data_source` is `merchant` or `example`; never present sample inputs as actual store costs.
- Compute amounts on the server with Decimal and round every cost/fee line half-up to integer fen. Return ingredients, fees, overhead allocations and profit reconciliation.
- Ingredient cost includes procurement units, net recipe use and yield. Supported compatible groups: `g/kg`, `ml/l`, and identical count units `piece/portion/bag/bottle`.
- Separate product gross profit, contribution after channel fees, and estimated profit after monthly overhead allocation. The latter is an operating estimate, not accounting net profit.
- Channel fees and settlements are manual assumptions. Platform subsidy is an additional merchant receipt; do not add a consumer discount twice. There are no default market commission rates.
- Store isolation, existing owner auth/CSRF, optimistic versions, immutable saved versions and confirmation are required. All arithmetic is deterministic and needs no model/key.
- Monthly overhead rows contain the share assigned to this package, not automatically the entire store bill. Merchants distribute store overhead across packages before entry; worksheets do not allocate across one another. Do not count the same labor or energy in both per-package costs and monthly overhead. Expected volume is this package's redeemed volume.
- Settlement fields represent receipts after all entered channel fees. Some influencer fees or taxes may be paid separately; the UI labels the result as an estimate after fees, not a reconciled platform settlement.

## Operational Assumptions

Small merchant workloads: up to 100 saved worksheets per store, 100 ingredient lines, 30 variable/overhead lines, 12 fees per channel. Debounce server preview; display a stale state while editing. No network/model dependency beyond the application server. Source and migrations are delivered with the existing application; durable storage uses its PostgreSQL deployment.

## API Contract

Prefix `/api/v1/costing`.

- `POST /preview`: body `WorksheetInput`, response `Calculation`.
- `GET /worksheets`: array of current `Worksheet` records, newest first (limit 100).
- `GET /worksheets/{uuid}`: current `Worksheet`.
- `PUT /worksheets/{uuid}`: `{expected_version: 0 | currentVersion, data: WorksheetInput}`. New records use a client UUID and expected version 0. Retrying an identical save is idempotent; stale differing writes return 409.
- `POST /worksheets/{uuid}/confirm`: `{expected_version, content_hash}`. Requires merchant source, reviewed costs, reviewed selected-channel fees, no blocking warnings. Confirmation means the merchant checked the inputs, not that the platform reconciled them.
- `GET /worksheets/{uuid}/versions`: immutable saved snapshots as `Worksheet[]`, newest first.
- `GET /worksheets/{uuid}/export?version=N`: `{filename, content}` with BOM UTF-8 CSV string and formula-safe text cells. Export a precise saved version, including source/confirmation and full line items.

`WorksheetInput`:

```ts
{
  name: string; note: string; data_source: 'merchant' | 'example';
  selected_platform: 'DOUYIN_LIFE' | 'MEITUAN_CATERING' | 'TAOBAO_SHANGOU_INSTORE';
  sale_price_fen: number; merchant_discount_fen: number; platform_subsidy_fen: number;
  target_margin_bps: number; monthly_volume: number | null; costs_reviewed: boolean;
  ingredients: { id: string; dish: string; name: string; purchase_price_fen: number;
    purchase_quantity: string; purchase_unit: string; usage_quantity: string; usage_unit: string; yield_bps: number }[];
  variable_costs: { id: string; name: string; category: 'packaging' | 'seasoning' | 'labor' | 'energy' | 'other'; amount_fen: number }[];
  overheads: { id: string; name: string; monthly_cost_fen: number }[];
  channels: { platform: string; rates_reviewed: boolean;
    fees: { id: string; name: string; kind: 'platform' | 'influencer' | 'payment' | 'tax' | 'other';
      rate_bps: number; fixed_fen: number; basis: 'sale_price' | 'customer_paid' | 'merchant_receivable' }[] }[];
}
```

`Calculation`:

```ts
{
  rule_version: string;
  customer_paid_fen: number; merchant_receivable_fen: number;
  ingredient_total_fen: number; variable_total_fen: number; direct_cost_fen: number;
  monthly_overhead_fen: number; allocated_overhead_fen: number | null;
  ingredient_lines: {id: string; cost_fen: number}[];
  channels: {platform: string; fee_lines: {id: string; basis_fen: number; amount_fen: number}[];
    fee_total_fen: number; settlement_fen: number;
    product_gross_profit_fen: number; product_gross_margin_bps: number | null;
    contribution_profit_fen: number; contribution_margin_bps: number | null;
    estimated_profit_fen: number | null; estimated_margin_bps: number | null;
    monthly_estimated_profit_fen: number | null; break_even_price_fen: number | null;
    target_price_fen: number | null; break_even_volume: number | null;
  }[];
  warnings: {code: string; message: string; blocking: boolean; platform?: string}[];
}
```

Margins use merchant receipts before fees as denominator. Direct costs include ingredients plus all per-package variable rows. Ingredient-only gross profit can be reconciled through ingredient_total. Overhead allocation is monthly total / expected monthly redeemed packages. Monthly estimate = contribution per package * expected packages - monthly overhead. Break-even volume = ceil(monthly overhead / positive contribution). Price suggestions include overhead, obey the selected fee basis and fixed discounts/subsidy. If positive overhead cannot be allocated because monthly volume is unknown, both price suggestions are unavailable. They are cost-based estimates and do not predict sales.

The displayed per-package overhead is half-up rounded to fen. Price inversion uses the exact monthly overhead / volume ratio, and monthly profit subtracts the actual monthly total, so a rounded allocation cannot hide a monthly loss. A nonzero allocation remainder adds an `OVERHEAD_ROUNDING` notice.

Losses are visible warnings and may be confirmed deliberately by the merchant (for example for a loss-leading campaign). A missing cost review, missing selected-channel fee review, unallocated positive overhead or example data prevents confirmation. Cost review does not prove platform settlement or tax reconciliation. Forecasts assume the entered package mix and volume; do not add the same labor/energy cost in both per-order costs and monthly overhead.

`Worksheet`: `{id, version, status: 'draft'|'confirmed', content_hash, data: WorksheetInput, calculation: Calculation, created_at, updated_at, confirmed_at: string|null}`.

## Validation and Verification

Reject invalid units, zero yield, negative inputs, nonfinite decimals, duplicate IDs/platforms, impossible discounts, overly large data, and unsupported platforms. Zero fee rates remain visible and need merchant review. Warn on losses, unreviewed assumptions, example data and unavailable overhead allocation/price solution. Versions must retain original inputs and calculations after edits. Verify arithmetic by hand examples and property boundaries, cross-store access, stale writes, confirmation invalidation, CSV safety and desktop/mobile use.
