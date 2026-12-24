(function (root) {
  const scale = 100000000;
  function asInt(raw) {
    const [a, b = ""] = String(raw).split(".");
    if (!/^\d{1,6}(\.\d{1,8})?$/.test(String(raw))) return 0;
    return Number(a) * scale + Number(b.padEnd(8, "0"));
  }
  function line(o, need) {
    if (
      !Number.isInteger(need) ||
      need < 1 ||
      !Number.isInteger(o.min) ||
      o.min < 1 ||
      !Number.isInteger(o.step) ||
      o.step < 1 ||
      o.disabled
    )
      return null;
    let count = o.min + Math.ceil(Math.max(0, need - o.min) / o.step) * o.step;
    let price = o.price;
    for (let [breakpoint, p] of o.tiers || []) {
      if (count >= breakpoint) price = p;
    }
    if (
      !asInt(price) ||
      count > 9999999 ||
      (o.stock != null && o.stock < count)
    )
      return null;
    let subtotal = Number(
      (BigInt(asInt(price)) * BigInt(count) + 500000n) / 1000000n,
    );
    if (!Number.isSafeInteger(subtotal)) return null;
    return { ...o, need, count, price, subtotal };
  }
  function plan(doc, n, fees) {
    const sites = Array.from(new Set(doc.quotes.map((o) => o.site)));
    const haveFees = sites.every((s) => Number.isInteger(fees[s]));
    let options = new Map([[0, { sum: 0, picks: [], mask: 0 }]]),
      unsolved = [];
    for (const row of doc.rows) {
      const choices = doc.quotes
        .filter((o) => o.row === row.id)
        .map((o) => line(o, row.qty * n))
        .filter(Boolean);
      if (
        !choices.length ||
        row.flags.some((f) => /重复|异常|不符|不贴/.test(f))
      ) {
        unsolved.push(row.id);
        continue;
      }
      const next = new Map();
      for (const path of options.values())
        for (const o of choices) {
          const bit = 1 << sites.indexOf(o.site),
            mask = path.mask | bit;
          const sum =
            path.sum +
            o.subtotal +
            (path.mask & bit || !haveFees ? 0 : fees[o.site]);
          if (!next.has(mask) || next.get(mask).sum > sum)
            next.set(mask, { mask, sum, picks: [...path.picks, o] });
        }
      options = next;
    }
    const best = [...options.values()].sort(
      (a, b) =>
        a.sum - b.sum ||
        a.mask.toString(2).replaceAll("0", "").length -
          b.mask.toString(2).replaceAll("0", "").length,
    )[0];
    return {
      ...best,
      unsolved,
      haveFees,
      sites,
      groups: sites.filter((_, i) => best.mask & (1 << i)),
    };
  }
  if (typeof module !== "undefined") module.exports = { plan, line };
  else root.cost = { plan, line };
})(globalThis);
