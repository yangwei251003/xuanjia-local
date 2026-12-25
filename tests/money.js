const assert = require("node:assert/strict"),
  p = require("../ui/compare.js"),
  c = require("../ui/cost.js");
const a = { ok: true, min: 800, cut: 100, group: "平台" },
  b = { ...a, cut: 110 },
  s = { ...a, group: "运费", cut: 600 };
assert.equal(p.optimize(1000, 200, [a, b, s], true).total, 890);
assert.equal(p.optimize(1000, 200, [a, b, s], false).total, 1000);
assert.equal(
  p.optimize(
    1000,
    0,
    [
      { ...a, ok: false },
      { ...b, min: 2000 },
    ],
    true,
  ).total,
  1000,
);
assert.equal(p.per({ amount: 3000, size: 2, unit: "kg" }).value, 150);
const sample = [
  { amount: 3300, kind: "confirmed", fit: "符合" },
  { amount: 2000, kind: "reference", fit: "符合", preferred: true },
  { amount: 2, kind: "confirmed", fit: "排除" },
];
assert.equal(p.rank(sample, 5000, "total").pick.amount, 3300);
assert.equal(p.rank(sample, 100, "total").pick, undefined);
let doc = {
  rows: [
    { id: 1, qty: 3, flags: [] },
    { id: 2, qty: 1, flags: [] },
    { id: 3, qty: 1, flags: [] },
  ],
  quotes: [
    { site: "lc", row: 1, min: 50, step: 1, price: "0.0568" },
    {
      site: "lc",
      row: 2,
      min: 1,
      step: 1,
      price: "3.33",
      tiers: [
        [1, "3.33"],
        [10, "2.78"],
      ],
    },
    { site: "ic", row: 2, min: 1, step: 1, price: "3.2085" },
  ],
};
assert.equal(c.plan(doc, 1, {}).sum, 605);
assert.equal(c.plan(doc, 1, { lc: 0, ic: 500 }).sum, 617);
assert.equal(c.plan(doc, 10, { lc: 0, ic: 500 }).sum, 3064);
assert.deepEqual(c.plan(doc, 1, {}).unsolved, [3]);
assert.equal(c.line({ min: 10, step: 5, price: "0.01" }, 12).count, 15);
assert.equal(c.line({ min: 1, step: 1, price: "0.01", stock: 2 }, 3), null);
console.log(
  "PASS: coupon thresholds and exclusions, package units, evidence tiers, BOM breaks and joint freight",
);

// 推荐可以比最低价贵；同一平台的其他店铺不是跨平台价差。
const quote = { site: "ic", amount: 204, fit: "符合", kind: "public" };
const second = {
  ...quote,
  site: "lc",
  amount: 333,
  preferred: true,
  kind: "page",
};
const offers = [
  second,
  { ...quote, amount: 205 },
  quote,
  { ...quote, amount: 1, site: "jd", condition: "会员专享" },
];
const decision = p.rank(offers, null, "total");
assert.equal(decision.pick, quote);
assert.equal(decision.recommended, second);
assert.equal(decision.diff, 129);
assert.equal(decision.count, 3);
assert.equal(p.rank([quote, { ...quote, site: "lc" }], null, "total").diff, 0);
assert.equal(
  p.rank([quote, { ...quote, amount: 300 }], null, "total").diff,
  null,
);
for (const o of [
  { kind: "reference" },
  { aged: true },
  { condition: "新客" },
  { fit: "排除" },
  { fit: "待核" },
]) {
  assert.equal(p.rank([{ ...quote, ...o }], null, "total").pick, undefined);
}
const two = [
  { ...quote, size: 100, unit: "g" },
  { ...second, size: 0.2, unit: "kg" },
];
assert.equal(p.rank(two, null, "unit").pick.site, "lc");
assert.equal(p.rank(two, null, "total").pick.site, "ic");
console.log(
  "PASS: comparable prices, different stores, recommended vs cheapest, ties, unverified and per-unit prices",
);
