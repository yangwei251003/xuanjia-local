/* 所有订单金额用分。优惠只有明确可用才计算，不推定跨门槛的叠加。 */
(function (root) {
  const cents = (v) => {
    const s = String(v ?? "").trim();
    if (!/^\d{1,7}(\.\d{1,2})?$/.test(s)) return null;
    const n =
      Number(s.split(".")[0]) * 100 +
      Number((s.split(".")[1] || "").padEnd(2, "0"));
    return n <= 100000000 ? n : null;
  };
  const amount = (n) => (n == null ? "待核价" : "¥" + (n / 100).toFixed(2));
  const unitNames = {
    piece: ["件", 1],
    sheet: ["抽", 1],
    g: ["100 g", 100],
    ml: ["100 mL", 100],
    bag: ["包", 1],
    roll: ["卷", 1],
    kg: ["100 g", 100],
    l: ["100 mL", 100],
  };
  function optimize(base, ship, coupons, stack) {
    if (
      !Number.isSafeInteger(base) ||
      base <= 0 ||
      !Number.isSafeInteger(ship) ||
      ship < 0
    )
      throw Error("请填写正确的商品金额和运费");
    const active = coupons.filter(
      (c) => c.ok && c.cut > 0 && c.min >= 0 && c.min <= base,
    );
    let best = { total: base + ship, chosen: [] };
    function visit(i, goods, freight, list) {
      if (
        goods + freight < best.total ||
        (goods + freight === best.total && best.chosen.length > list.length)
      )
        best = { total: goods + freight, chosen: list };
      if (list.length && !stack) return;
      for (; i < active.length; i++) {
        const c = active[i],
          isShip = c.group === "运费";
        if (
          list.some((x) => x.group === c.group) ||
          (!isShip && c.cut >= goods)
        )
          continue;
        if (isShip && freight <= 0) continue;
        visit(
          i + 1,
          isShip ? goods : goods - c.cut,
          isShip ? Math.max(0, freight - c.cut) : freight,
          [...list, c],
        );
      }
    }
    if (active.length > 12) throw Error("单笔最多比较 12 张券");
    visit(0, base, ship, []);
    return { ...best, saved: base + ship - best.total };
  }
  function per(o) {
    const u = unitNames[o.unit];
    if (!u || !o.size || !o.amount) return null;
    return {
      label: u[0],
      value:
        (o.amount * u[1]) /
        (o.size * (["kg", "l"].includes(o.unit) ? 1000 : 1)),
    };
  }
  function conditional(o) {
    return (
      !!o.aged ||
      /(?:新客|会员专享|仅会员|返现|限地区|国补|以旧换新|满\d|需领|需凑|预售|定金|限时|拼单|拼团|秒杀|历史|过期|需券|需用券|学生价|新人)/.test(
        o.condition || "",
      )
    );
  }
  function rank(items, budget, mode) {
    const appropriate = items.filter(
      (x) =>
        x.amount > 0 &&
        x.fit === "符合" &&
        !x.aged &&
        (!budget || x.amount <= budget),
    );
    const tier = (o) =>
      (({ confirmed: 0, estimate: 1, page: 2, public: 3, reference: 4 })[
        o.kind
      ] ?? 8) + (conditional(o) && o.kind !== "confirmed" ? 1 : 0);
    const bestTier = appropriate.length
      ? Math.min(...appropriate.map(tier))
      : Infinity;
    const pool = appropriate.filter((o) => tier(o) === bestTier);
    const normalized =
      mode === "unit" &&
      pool.length > 0 &&
      pool.every((v) => per(v) && per(v).label === per(pool[0])?.label);
    const score = (x) => (normalized ? per(x).value : x.amount);
    const candidates = pool.sort(
      (a, b) => score(a) - score(b) || a.amount - b.amount,
    );
    const pick =
      mode === "value"
        ? candidates.find((x) => x.preferred) || candidates[0]
        : candidates[0];
    if (pick && candidates[0] !== pick) {
      candidates.splice(candidates.indexOf(pick), 1);
      candidates.unshift(pick);
    }
    const sorted = [
      ...candidates,
      ...items
        .filter((o) => !pool.includes(o))
        .sort(
          (a, b) =>
            Number(a.fit === "排除") - Number(b.fit === "排除") ||
            Number(!!a.aged) - Number(!!b.aged) ||
            tier(a) - tier(b) ||
            (a.amount || Infinity) - (b.amount || Infinity),
        ),
    ];
    return {
      pick,
      sorted,
      normalized,
      count: pool.length,
      diff: pick && pool.length > 1 ? score(pool[1]) - score(pick) : 0,
    };
  }
  const api = { cents, amount, per, optimize, rank, conditional };
  if (typeof module !== "undefined") module.exports = api;
  else root.pricing = api;
})(globalThis);
