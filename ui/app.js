"use strict";
const $ = (id) => document.getElementById(id),
  all = (s) => [...document.querySelectorAll(s)];
const escapeHTML = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (x) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        x
      ],
  );
const e = escapeHTML,
  label = (site) => platforms[site]?.name || site;
const amount = pricing.amount,
  cents = pricing.cents;
const local = location.hostname === "127.0.0.1";
const token = local
  ? location.hash.slice(1) || sessionStorage.getItem("xj")
  : "";
if (token) {
  sessionStorage.setItem("xj", token);
  history.replaceState(null, "", "/");
}
let platforms = {},
  permits = [],
  sample,
  board,
  ai,
  mode = "bom",
  multiple = 1,
  fees = {},
  searchTerm = "",
  filter = "all",
  job = null,
  uid = 0,
  offers = [],
  list = [],
  shopResult,
  quoteFilter = false,
  toastTimer;
const mklink = (u, t) => {
  try {
    const l = new URL(u);
    if (l.protocol !== "https:" || l.username || l.password) return "";
    return `<a target="_blank" rel="noopener noreferrer" href="${e(l.href)}">${e(t)} ↗</a>`;
  } catch {
    return "";
  }
};
const siteOptions = (selected) =>
  Object.keys(platforms)
    .map(
      (s) =>
        `<option value="${s}" ${selected === s ? "selected" : ""}>${e(label(s))}</option>`,
    )
    .join("");
const checked = (id) => all("#" + id + " input:checked").map((i) => i.value);
const boxes = (sites, picks) =>
  sites
    .map(
      (s) =>
        `<label><input type="checkbox" value="${e(s)}" ${picks.includes(s) ? "checked" : ""}>${e(label(s))}</label>`,
    )
    .join("");
function toast(msg) {
  if ($("modal").open) {
    let b = $("message");
    if (!b) {
      b = document.createElement("div");
      b.id = "message";
      b.className = "tip";
      $("mb").append(b);
    }
    b.textContent = msg;
    b.scrollIntoView({ block: "nearest" });
    return;
  }
  clearTimeout(toastTimer);
  $("toast").textContent = msg;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => ($("toast").hidden = true), 5200);
}
async function api(op, params = {}) {
  if (!token)
    throw Error(
      "此预览仅展示本地界面。运行 Windows 版后可以调用 Codex 和平台。",
    );
  let r;
  try {
    r = await fetch("/api", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-XuanJia": token },
      body: JSON.stringify({ ...params, op }),
    });
  } catch {
    throw Error("本机服务已关闭，请重新打开选价。");
  }
  const d = await r.json();
  if (!r.ok) throw Error(d.error || "会话失效，请重新打开选价。");
  return d.value;
}
function on(id, fn) {
  if (!$(id)) return;
  $(id).onclick = async (ev) => {
    const el = ev.currentTarget;
    if (el.disabled) return;
    el.disabled = true;
    try {
      await fn(ev);
    } catch (err) {
      toast(err.message);
    } finally {
      el.disabled = false;
    }
  };
}
function bind(s, fn) {
  for (const el of all(s))
    el.onclick = async (ev) => {
      if (el.disabled) return;
      el.disabled = true;
      try {
        await fn(el, ev);
      } catch (err) {
        toast(err.message);
      } finally {
        el.disabled = false;
      }
    };
}
function modal(title, body) {
  $("mt").textContent = title;
  $("mb").innerHTML = body;
  if (!$("modal").open) $("modal").showModal();
  $("modal").scrollTop = 0;
}
function closeDialog() {
  $("modal").close();
}
on("dismiss", closeDialog);
function tab(t) {
  mode = t;
  all(".tab").forEach((x) => (x.hidden = x.id !== t));
  all("nav button").forEach((x) =>
    x.classList.toggle("on", x.dataset.tab === t),
  );
}
bind("[data-tab]", (el) => tab(el.dataset.tab));
on("help", () =>
  modal(
    "如何使用选价",
    `<h3>硬件项目</h3><p>输入“CH340C 下载板”查找公开项目，也可粘贴工程链接，或导入自己的 CSV / XLSX。查看物料后点「AI 逐项选型」。点击任一行的「核对」可打开原厂、同款和备选来源，添加价格阶梯。运费全部填好后，系统才把它计入合单选择。</p><h3>日常购物</h3><p>在商品比价中选择平台，填写用途和预算。查询分批显示候选链接，结束后显示模型的简短建议与可追溯报价。没有价格时可以手动录入或从获准的平台读取。普通账号下，领券、提交与支付在官方页完成。</p><h3>使用与隐私</h3><p>模型固定为 GPT‑6.3 Astra。新查询消耗 ChatGPT 账号的 Codex 额度，10 分钟内同一请求优先使用本次运行的缓存。「重新查价」会跳过缓存。退出前请导出需要保存的结果。</p>`,
  ),
);
on("quit", async () => {
  await api("close");
  window.close();
  document.body.innerHTML =
    '<main class="wrap">已退出选价，可以关闭此窗口。</main>';
});
const openShop = async (site, kind, extras = {}) =>
  api("browser", { site, kind, ...extras });
function accounts() {
  $("accountList").innerHTML = Object.keys(platforms)
    .map(
      (s) =>
        `<div class="account"><span class="platform">${label(s)[0]}</span><strong>${e(label(s))}</strong>${permits.includes(s) ? "<small>本次已授权</small>" : ""}<div class="right"></div>${platforms[s].cart ? `<button class="link" data-cart="${s}">购物车</button>` : ""}<button class="ghost" data-login="${s}">打开登录</button></div>`,
    )
    .join("");
  $("permits").innerHTML = boxes(
    Object.keys(platforms).filter((s) => !["lc", "ic"].includes(s)),
    permits,
  );
  $("scan").hidden = permits.length === 0;
  bind("[data-cart]", async (el) =>
    toast((await openShop(el.dataset.cart, "cart")).message),
  );
  bind("[data-login]", async (el) =>
    toast((await openShop(el.dataset.login, "home")).message),
  );
}
on("permit", async () => {
  permits = await api("sites", { allowed: checked("permits") });
  accounts();
  renderShop();
  toast("已保存本次会话的授权范围");
});
function jobInfo(a) {
  return a
    ? `<small>${e(a.cached ? "缓存 · " : "")}${e(a.checked)} · ${e(a.sourceCount)} 个检索来源 · ${Math.round(a.seconds || 0)} 秒</small>`
    : "";
}
async function start(data) {
  if (job) throw Error("正在查询，请先停止或等待当前任务结束");
  await api("start", data);
  job = data.mode;
  if (job === "shop") $("query").readOnly = true;
  $("job").hidden = false;
  $("progress").textContent = "正在启动本机 Codex";
  $("first").innerHTML = "";
  $("elapsed").textContent = "";
  poll();
}
async function poll() {
  try {
    const d = await api("status");
    $("elapsed").textContent =
      Math.max(0, Math.floor(Date.now() / 1000 - d.started)) + " 秒";
    $("progress").textContent = d.progress || "正在核验";
    $("first").innerHTML = (d.links || [])
      .slice(0, 4)
      .map((x) => mklink(x.url, label(x.site) + " · " + x.title.slice(0, 12)))
      .join("");
    if (d.status === "running") {
      if (
        job === "bom" &&
        board &&
        d.prices?.length &&
        board.pricedAt !== d.prices.length
      ) {
        board.pricedAt = d.prices.length;
        mergeQuotes(d.prices);
        renderBoard();
      }
      setTimeout(poll, 1000);
      return;
    }
    const type = job;
    job = null;
    $("query").readOnly = false;
    $("job").hidden = true;
    if (d.status === "error" && !d.partial) {
      $("alert").hidden = false;
      $("alert").textContent = d.message;
      return;
    }
    const res = d.result || d.partial;
    $("alert").hidden = !d.message;
    if (d.message) $("alert").textContent = d.message + "，保留已完成的分组。";
    if (type === "bom" || type === "stock") {
      if (type === "bom") {
        ai = res;
        board.rechecked = true;
      } else if (!res.autoQuotes?.length) {
        toast("未查到可读的现货阶梯价，保留原有报价。");
        return;
      }
      if (res.autoQuotes?.length) mergeQuotes(res.autoQuotes);
      renderBoard();
    } else {
      shopResult = res;
      renderShop();
    }
    toast("查询已完成");
  } catch (err) {
    job = null;
    $("query").readOnly = false;
    $("job").hidden = true;
    toast(err.message);
  }
}
on("cancel", async () => {
  await api("cancel");
  $("progress").textContent = "正在停止本次查询";
});
function mergeQuotes(rows) {
  const affected = new Set(rows.map((q) => q.row));
  board.quotes = board.quotes.filter(
    (q) => !(q.automatic && affected.has(q.row)),
  );
  for (const q of rows)
    if (
      !board.quotes.some(
        (x) => x.row === q.row && x.url === q.url && !x.automatic,
      )
    )
      board.quotes.push(q);
}
function loadBoard(d) {
  if (job === "bom" || job === "stock") throw Error("请先停止当前 BOM 任务");
  board = structuredClone(d);
  ai = board.analysis || null;
  multiple = 1;
  fees = {};
  searchTerm = "";
  filter = "all";
  $("projects").innerHTML = "";
  renderBoard();
}
async function readProject(q) {
  $("projects").innerHTML = "<p>正在读取工程并展开 BOM 表…</p>";
  try {
    loadBoard(await api("project", { q }));
  } finally {
    $("projects").innerHTML = "";
  }
}
on("find", async () => {
  const q = $("project").value.trim();
  if (!q) throw Error("请输入工程关键词或立创开源硬件链接");
  if (q.startsWith("https://")) return readProject(q);
  $("projects").innerHTML = "<p>正在立创开源硬件平台查找项目…</p>";
  try {
    const d = await api("find", { q });
    $("projects").innerHTML =
      `<div class="rowtitle flex"><h2>选择一个公开工程</h2>${mklink(d.url, "查看全部项目")}<button id="hideList" class="link right">收起</button></div>` +
      d.projects
        .map(
          (x, i) =>
            `<button class="project" data-project="${i}">${e(x.title)}<small>${e(x.description)}</small></button>`,
        )
        .join("");
    bind("[data-project]", (el) =>
      readProject(d.projects[+el.dataset.project].url),
    );
    on("hideList", () => ($("projects").innerHTML = ""));
  } catch (err) {
    $("projects").innerHTML = "";
    throw err;
  }
});
$("project").onkeydown = (ev) => {
  if (ev.key === "Enter" && !ev.isComposing) $("find").click();
};
on("filebtn", () => $("file").click());
$("file").onchange = async (ev) => {
  try {
    const f = ev.target.files[0];
    if (!f) return;
    if (f.size > 6000000) throw Error("文件过大，请仅保留物料表");
    const file = await new Promise((yes, no) => {
      const r = new FileReader();
      r.onload = () => yes(r.result.split(",")[1]);
      r.onerror = no;
      r.readAsDataURL(f);
    });
    loadBoard(await api("import", { file, name: f.name }));
  } catch (err) {
    toast(err.message);
  } finally {
    ev.target.value = "";
  }
};
on("paste", () => {
  modal(
    "粘贴物料表",
    `<p>请一起复制表头。支持中英文列名、制表符和 CSV。</p><textarea rows="9" id="pasted" placeholder="型号,封装,数量,立创编号&#10;CH340C,SOP-16,1,C84681"></textarea><div class="flex actions"><button id="import" class="primary">读入清单</button></div>`,
  );
  on("import", async () => {
    const d = await api("import", { paste: $("pasted").value });
    loadBoard(d);
    closeDialog();
  });
});
on("sample", () => loadBoard(sample));
const getLine = (id) => ai?.lines?.find((x) => x.row === id);
const fmtPkg = (x) => (x.pkg || "封装待核").split("_L")[0];
const verdict = (x) =>
  getLine(x.id)?.verdict || (x.flags.length ? "待核" : "待选型");
const badge = (t) =>
  `<span class="badge ${t === "同款" ? "" : t === "排除" ? "bad" : t === "候选" ? "tag" : "warn"}">${e(t)}</span>`;
function renderBoard() {
  const body = $("bomBody");
  if (!board) {
    body.innerHTML = `<div class="empty"><h3>先导入一份 BOM，或查找项目</h3><p>支持型号、数量、封装、位号与立创编号，接受常用中英文表头。</p><button id="tryProject" class="ghost">试试 CH340C 下载板</button></div>`;
    on("tryProject", () => {
      $("project").value = "CH340C 下载板";
      $("find").click();
    });
    return;
  }
  const rows = board.rows,
    plan = cost.plan(board, multiple, fees),
    n = rows.filter((r) => verdict(r) === "同款").length;
  body.innerHTML = `<div class="flex rowtitle"><h2>${e(board.title)}</h2>${board.sample ? '<span class="tag">实测样例 · 非实时</span>' : ""}${mklink(board.url, "原工程")}<div class="right"></div><button class="ghost" id="stock">查实时库存与价格</button><button class="ghost" id="matchlist">立创配单表 ↓</button><button class="ghost" id="export">导出清单 ↓</button><button class="primary" id="analyze">${ai ? "重新核验" : "AI 逐项选型"}</button></div>
 <div class="flex metrics"><div class="flex"><span>制作数量</span><input id="mult" type="number" min="1" max="999" step="1" value="${multiple}"><span>块</span><button class="link" id="shipping">设置运费</button>${mklink("https://bom.szlcsc.com/", "立创 BOM 配单")}</div>${jobInfo(ai)}</div>
 <div class="stats"><div class="stat"><small>物料行 / 所需件数</small><b>${rows.length} / ${rows.reduce((s, x) => s + x.qty, 0) * multiple}</b></div><div class="stat"><small>同款匹配</small><b>${n}</b><span>其余 ${rows.length - n} 行需核对</span></div><div class="stat"><small>已计价 · 另有 ${board.quotes.filter((q) => q.disabled).length} 条候选报价</small><b>${plan.picks.length} / ${rows.length}</b><span>行</span></div><div class="stat"><small>${plan.unsolved.length ? "已报价行小计" : "清单估算"} · ${plan.haveFees && plan.picks.length ? "含所填运费" : "未含运费"}</small><b>${plan.picks.length ? amount(plan.sum) : "待核价"}</b><span>${plan.groups.map(label).join(" + ")}</span></div></div>
 ${ai ? `<div class="explain"><div><b>选购建议</b>${e(ai.advice)}<div class="sub">${board.sample && !board.rechecked ? "样例按 1 块计算，初次报价采集于 " + e(board.stamp) : "模型建议基于上次查询的配置"}，调整参数后以上方重算金额为准。</div></div><div><b>装配前核对</b>${e(ai.risks || "仍需核对原理图与封装。")}</div></div>` : "<p>请先检查数量与封装。选型后可逐行查看型号、备选方案和来源。</p>"}
 <div class="box noshadow"><div class="toolbar flex"><h3>采购明细</h3><span class="muted">点击核对，比较各平台</span><div class="right"></div><input id="filterText" placeholder="搜索型号或位号" value="${e(searchTerm)}"><select id="filter"><option value="all">全部物料</option><option value="check">需核对</option><option value="priced">有报价</option><option value="missing">缺报价</option></select></div><div class="tbl"><table><thead><tr><th>物料 / 型号</th><th>位号 / 封装</th><th>需用</th><th style="width:29%">AI 选型</th><th>状态</th><th>采购小计</th><th></th></tr></thead><tbody id="parts"></tbody></table></div></div>`;
  $("filter").value = filter;
  $("filter").onchange = () => {
    filter = $("filter").value;
    renderParts(plan);
  };
  $("filterText").oninput = () => {
    searchTerm = $("filterText").value;
    renderParts(plan);
  };
  $("mult").onchange = () => {
    multiple = Math.max(1, Math.min(999, Math.floor(+$("mult").value) || 1));
    renderBoard();
  };
  on("stock", () =>
    start({
      mode: "stock",
      refresh: true,
      sites: ["ic"],
      rows: board.rows,
      lines: ai?.lines || [],
    }),
  );
  on("shipping", shipping);
  on("export", download);
  on("matchlist", exportForMerchant);
  on("analyze", analyze);
  renderParts(plan);
}
function renderParts(plan) {
  $("parts").innerHTML =
    board.rows
      .map((r) => {
        const a = getLine(r.id),
          pick = plan.picks.find((x) => x.row === r.id),
          v = verdict(r);
        if (
          (filter === "priced" && !pick) ||
          (filter === "missing" && pick) ||
          (filter === "check" && v === "同款")
        )
          return "";
        if (
          searchTerm &&
          !Object.values(r)
            .join(" ")
            .toLowerCase()
            .includes(searchTerm.toLowerCase()) &&
          !a?.choice?.toLowerCase().includes(searchTerm.toLowerCase())
        )
          return "";
        return `<tr><td><strong>${e(r.mpn || r.name || r.code)}</strong><small>${e([r.name !== r.mpn ? r.name : "", r.code].filter(Boolean).join(" · ") || r.brand)}</small></td><td>${e(r.refs || "—")}<small>${e(fmtPkg(r))}</small></td><td>${r.qty * multiple || "?"}</td><td>${e(a?.choice || "待选型")}<small>${e(a?.reason || r.flags.join("，"))}</small></td><td>${badge(v)}</td><td>${pick ? `<strong>${amount(pick.subtotal)}</strong><small>${label(pick.site)} × ${pick.count}</small>` : "<small>待核价</small>"}${board.quotes.some((q) => q.disabled && q.row === r.id) ? `<small class="badge warn">${board.quotes.filter((q) => q.disabled && q.row === r.id).length} 条候选</small>` : ""}</td><td class="tdend"><button class="link" data-r="${r.id}">核对 ›</button></td></tr>`;
      })
      .join("") || '<tr><td colspan="7">没有符合筛选条件的物料</td></tr>';
  bind("[data-r]", (el) => rowDialog(+el.dataset.r));
}
function analyze() {
  modal(
    "AI 逐项选型与查价",
    `<p>共 ${board.rows.length} 行，按每组 20 行调用本机 Codex，预计 ${Math.ceil(board.rows.length / 20)} 组。发送型号、品牌、规格、数量、立创编号及已录入报价，不上传原始文件。</p><div class="chips" id="partsSites">${boxes(Object.keys(platforms), ["lc", "ic", "jd", "tb", "tm", "pdd"])}</div><p>可补充项目需求和选料要求</p><textarea id="require" maxlength="240" rows="3" placeholder="例如 只买原厂小批量现货，替代型号必须引脚兼容"></textarea><div class="actions flex"><button class="primary" id="runBOM">开始核验 ${multiple} 块</button></div>`,
  );
  on("runBOM", async () => {
    await start({
      mode: "bom",
      refresh: !!ai,
      desc: board.desc || "",
      rows: board.rows.map((r) => ({ ...r, qty: r.qty * multiple })),
      quotes: board.quotes,
      sites: checked("partsSites"),
      need: "制作 " + multiple + " 块，用量已乘板数。" + $("require").value,
    });
    closeDialog();
  });
}

function rowDialog(id) {
  const r = board.rows[id - 1],
    a = getLine(id),
    q = [r.mpn || r.name, fmtPkg(r)].join(" ");
  modal(
    "物料 " + id + " · " + (r.name || r.mpn),
    `<div class="flex">${badge(verdict(r))}<strong>${e(a?.choice || r.mpn || r.code || r.name)}</strong></div>
 <div class="sub">${e([r.brand, r.code, r.refs, r.pkg, "需要 " + r.qty * multiple + " 件"].filter(Boolean).join(" · "))}</div>
 ${r.flags.length ? `<div class="tip">${e(r.flags.join(" · "))}</div>` : ""}
 ${a ? `<p>${e(a.reason)}</p><p>${e(a.alt)}</p><div class="links">${mklink(a.url, "首选来源")}${mklink(a.second_url, "备选或排除依据")}${a.source !== a.url && a.source !== a.second_url ? mklink(a.source, "佐证资料") : ""}</div>` : ""}
 <hr><h3>到平台查找</h3><div class="chips">${Object.keys(platforms)
   .map(
     (s) => `<button class="ghost" data-search="${s}">${label(s)} ↗</button>`,
   )
   .join("")}</div>
 <div class="sub">立创优先用编号查找，其他平台使用型号与封装。平台展示和库存可能变化。</div>
 <hr><div class="flex"><h3>报价与起购量</h3><button class="link right" id="addQ">＋ 录入同款报价</button></div>
 ${
   board.quotes
     .map((o, i) => {
       if (o.row !== id) return "";
       const p = cost.line({ ...o, disabled: false }, r.qty * multiple);
       return `<div class="bubble"><div class="flex"><strong>${label(o.site)}　${p ? amount(p.subtotal) : "需核对"}</strong>${mklink(o.url, "商品页")}<button class="link right" data-delete="${i}">移除</button></div>${p ? `¥${e(p.price)} × ${p.count}，起购 ${o.min}，余 ${p.count - p.need} 件` : ""}<br><small>${e(o.remark)}</small>${o.disabled ? `<div class="warn">规格或厂家需要确认，未纳入合计。<button class="link" data-confirm="${i}">核对后采用</button></div>` : ""}</div>`;
     })
     .join("") || "<p>暂无核价记录。核对料号、厂牌和封装后再计价。</p>"
 }
 <div id="newQuote"></div>`,
  );
  bind("[data-search]", async (el) => {
    const site = el.dataset.search;
    toast(
      (
        await openShop(site, "search", {
          q: site === "lc" && r.code ? r.code : q,
        })
      ).message,
    );
  });
  bind("[data-confirm]", (el) => {
    const q = board.quotes[+el.dataset.confirm];
    modal(
      "确认采用候选料",
      `<p>原需求　${e(r.name)}　${e(r.brand)}　${e(r.pkg)}</p><p>候选　${e(q.remark)}</p><div class="tip">请对照数据手册与焊盘核实。此操作仅调整预算，不会在商城购买。</div><div class="actions flex"><button id="no">返回</button><button class="primary" id="yes">已核实，纳入估价</button></div>`,
    );
    on("no", () => rowDialog(id));
    on("yes", () => {
      q.disabled = false;
      q.automatic = false;
      q.remark += " · 用户已确认";
      renderBoard();
      rowDialog(id);
    });
  });
  bind("[data-delete]", (el) => {
    board.quotes.splice(+el.dataset.delete, 1);
    renderBoard();
    rowDialog(id);
  });
  on("addQ", () => {
    $("newQuote").innerHTML =
      `<div class="fields"><label>平台<select id="qs">${siteOptions("lc")}</select></label><label>含税单价（元）<input id="qp" type="number" step="0.00000001" min="0"></label><label>起购量<input id="qm" type="number" value="1"></label><label>购买增量<input id="qstep" type="number" value="1"></label><label class="wide">可选，更多阶梯，如 10:2.78 50:2.37<input id="qt"></label><label class="wide">可选，完整商品链接<input id="qu"></label><label class="wide">核对说明<input id="qr" maxlength="65" placeholder="例如 原厂，含税，3 天发货"></label></div><label><input id="verified" type="checkbox">我已核对料号、厂牌、规格与封装</label><button id="saveq" class="primary">保存</button>`;
    $("newQuote").scrollIntoView({ block: "nearest" });
    on("saveq", async () => {
      const site = $("qs").value,
        price = $("qp").value,
        min = +$("qm").value,
        step = +$("qstep").value;
      const valid = (x) => /^\d{1,6}(\.\d{1,8})?$/.test(x) && +x > 0;
      if (
        !valid(price) ||
        ![min, step].every(
          (x) => Number.isInteger(x) && x > 0 && x <= 999999,
        ) ||
        !$("verified").checked
      )
        throw Error("请填写正数单价、整数起购量和增量，并确认规格");
      let url = "";
      if ($("qu").value.trim()) {
        const d = await api("check", { url: $("qu").value.trim() });
        if (d.site !== site) throw Error("平台与链接不匹配");
        url = d.url;
      }
      const tiers = [[min, price]];
      for (const pair of $("qt")
        .value.trim()
        .split(/[\s,，]+/)
        .filter(Boolean)) {
        const [threshold, p] = pair.split(/[:：]/);
        if (
          !/^\d{1,7}$/.test(threshold) ||
          +threshold <= tiers.at(-1)[0] ||
          !valid(p)
        )
          throw Error("请按数量递增填写阶梯，如 10:2.78 50:2.37");
        tiers.push([+threshold, p]);
      }
      board.quotes.push({
        site,
        price,
        min,
        step,
        url,
        row: id,
        tiers,
        remark: $("qr").value || "手动核价",
      });
      renderBoard();
      rowDialog(id);
    });
  });
}
function shipping() {
  const list = cost.plan(board, multiple, fees).sites;
  if (!list.length) return toast("先在「核对」中录入至少一行报价");
  modal(
    "按平台合单",
    `<p>每个平台按一个包裹算一次运费。请填全所有平台的运费，包邮填 0。如果店铺分开发货，请以实际结算页为准。</p>
 <div class="fields">${list.map((s) => `<label>${label(s)} 运费（元）<input type="number" min="0" step="0.01" id="fee-${s}" value="${fees[s] == null ? "" : fees[s] / 100}"></label>`).join("")}</div>
 <div class="actions flex"><button id="clearFees">清除运费</button><button class="primary" id="calcFees">比较合单方案</button></div>`,
  );
  on("clearFees", () => {
    fees = {};
    closeDialog();
    renderBoard();
  });
  on("calcFees", () => {
    const f = Object.fromEntries(
      list.map((s) => [s, cents($("fee-" + s).value)]),
    );
    if (Object.values(f).some((x) => x == null))
      throw Error("请填写所有平台的运费");
    fees = f;
    closeDialog();
    renderBoard();
    const plan = cost.plan(board, multiple, fees);
    toast(
      "报价覆盖 " +
        plan.picks.length +
        " 行，合计 " +
        amount(plan.sum) +
        "，使用 " +
        plan.groups.map(label).join("、"),
    );
  });
}
function download() {
  const plan = cost.plan(board, multiple, fees);
  const rows = [
    [
      "序号",
      "器件名称",
      "位号",
      "封装",
      "型号",
      "厂牌",
      "立创编号",
      "需求数量",
      "核对状态",
      "建议选型",
      "原因",
      "备选与提醒",
      "首选来源",
      "备选来源",
      "佐证",
      "平台",
      "购买量",
      "单价元",
      "小计元",
      "报价链接",
      "报价日期或备注",
    ],
  ];
  for (const x of board.rows) {
    const a = getLine(x.id),
      p = plan.picks.find((i) => i.row === x.id);
    rows.push([
      x.id,
      x.name,
      x.refs,
      x.pkg,
      x.mpn,
      x.brand,
      x.code,
      x.qty * multiple,
      verdict(x),
      a?.choice,
      a?.reason,
      a?.alt,
      a?.url,
      a?.second_url,
      a?.source,
      p ? label(p.site) : "",
      p?.count,
      p?.price,
      p ? (p.subtotal / 100).toFixed(2) : "",
      p?.url,
      p ? [board.stamp, p.remark].filter(Boolean).join(" ") : "",
    ]);
  }
  rows.push(
    [],
    ["已报价行数", plan.picks.length, "未计入行数", plan.unsolved.length],
    [
      "已报价小计",
      plan.picks.length ? (plan.sum / 100).toFixed(2) : "",
      plan.haveFees ? "含已填运费" : "未含运费",
    ],
    ["注意事项", ai?.risks],
  );
  saveCSV(rows, "选价-采购清单.csv");
}
function exportForMerchant() {
  const selected = board.rows.filter(
    (x) =>
      x.code &&
      x.qty > 0 &&
      !x.flags.some((t) => /重复|异常|不符|不贴/.test(t)),
  );
  if (!selected.length) return toast("清单中没有可用于配单的立创编号。");
  const rows = [["商品编号", "型号/规格", "用量", "封装", "品牌", "位号"]];
  for (const x of selected)
    rows.push([x.code, x.mpn || x.name, x.qty, x.pkg, x.brand, x.refs]);
  saveCSV(rows, "选价-立创配单-单板用量.csv");
  toast(
    "已导出 " +
      selected.length +
      " 个有编号的物料行。用量按单块板填写，平台配单时填写制作套数。",
  );
}
function saveCSV(rows, name) {
  const csv =
    "\ufeff" +
    rows
      .map((r) =>
        r
          .map(
            (x) =>
              '"' +
              String(x ?? "")
                .replace(/^\s*[=+\-@\t\r]/, (m) => "'" + m)
                .replaceAll('"', '""') +
              '"',
          )
          .join(","),
      )
      .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([csv], { type: "text/csv;charset=utf-8" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
on("selectAll", () => {
  const check = checked("sites").length !== Object.keys(platforms).length;
  all("#sites input").forEach((i) => (i.checked = check));
});
async function shopSearch(refresh) {
  const q = $("query").value.trim();
  if (!$("budget").validity.valid) throw Error("预算必须是有效的非负金额");
  if (!q || !checked("sites").length) throw Error("请输入商品和平台");
  const budget = cents($("budget").value);
  const need = $("need").value + (budget ? " 预算上限 " + amount(budget) : "");
  await start({
    mode: "shop",
    q,
    need,
    sites: checked("sites"),
    inputs: offers.filter((o) => !o.associated || o.associated === q),
    deep: $("deep").checked,
    refresh,
  });
  shopResult = null;
  renderShop();
}
on("go", () => shopSearch(false));
on("refresh", () => shopSearch(true));
$("query").onkeydown = (ev) => {
  if (ev.key === "Enter" && !ev.isComposing) $("go").click();
};
$("query").onchange = () => {
  if (!job) {
    shopResult = null;
    renderShop();
  }
};
$("budget").oninput = $("sort").onchange = () => renderShop();
const kinds = {
  confirmed: "手填结算价",
  estimate: "手填估算",
  page: "页面标价",
  public: "公开标价",
  reference: "促销参考",
  unpriced: "待核价",
};
function renderShop() {
  const res = shopResult;
  const current = offers.filter(
    (o) =>
      (!o.associated || o.associated === $("query").value.trim()) &&
      checked("sites").includes(o.site),
  );
  list = [
    ...current,
    ...(res?.items || []).filter(
      (x) =>
        checked("sites").includes(x.site) &&
        (!x.url || !current.some((o) => x.url === o.url)),
    ),
  ];
  const r = pricing.rank(list, cents($("budget").value), $("sort").value);
  const desc = r.pick
    ? `<div class="panel recommend"><strong>${$("sort").value === "value" && r.pick.preferred ? "AI 优先推荐" : "符合条件的参考选择"} · ${e(label(r.pick.site))} · ${e(r.pick.title)}</strong><p>${e(r.pick.note || r.pick.condition)} ${r.count > 1 ? "同一价格口径有 " + r.count + " 个候选。" : "仅一条同口径候选，无法认定跨平台最低。"} ${r.normalized ? "按单位价比较。" : $("sort").value === "unit" ? "净含量不全或单位不同，按总价比较。" : ""}</p></div>`
    : list.length || res
      ? '<div class="tip">暂无同时满足规格、预算和报价证据的候选。请核对下方商品或录入结算金额。</div>'
      : "";
  $("results").innerHTML =
    `${res ? `<div class="box pad"><div class="flex"><h3>AI 选购建议</h3>${jobInfo(res)}</div><p>${e(res.advice || "可核验的公开来源不足。")}</p>${res.findings.map((x) => `<div class="finding"><span class="badge">${e(x.topic)}</span>　${e(x.text)} ${mklink(x.source, "来源")}</div>`).join("")}<div class="sub">${e(res.limits)}</div></div>` : ""}${desc}${r.sorted
      .map((o) => {
        const i = list.indexOf(o),
          unit = pricing.per(o),
          allowed = permits.includes(o.site) && o.url;
        return `<article class="box pad ${o === r.pick ? "pick" : ""}"><div class="flex"><span class="badge">${e(label(o.site))}</span><strong class="offername">${e(o.title)}</strong><span class="tag">${e(kinds[o.kind])}</span><strong class="big">${amount(o.amount)}</strong></div>
 <p>${e([o.spec, o.note, o.condition].filter(Boolean).join(" · "))}</p>
 <div class="sub">${e(o.fit)} ${e(o.day || "")} ${o.aged ? "超过 7 天，不参与排序" : ""} ${unit ? " · " + amount(Math.round(unit.value)) + " / " + unit.label : ""}</div>
 ${o.proof ? `<div class="bubble">${e(o.proof)}　${mklink(o.priceSource, "价格出处")}</div>` : ""}
 <div class="flex">${mklink(o.source, "原始出处")}${offers.includes(o) ? `<button class="link" data-del="${i}">移除</button>` : ""}<div class="right"></div>
 <button class="ghost" data-edit="${i}">核价与算券</button>${allowed ? `<button class="ghost" data-inspect="${i}">读活动</button><button class="ghost" data-prepare="${i}">领券与备单</button>` : ""}
 <button class="primary" data-open="${i}">${o.url ? "打开商品" : "去平台找同款"} ↗</button></div></article>`;
      })
      .join(
        "",
      )}${list.length || res ? "" : '<div class="empty"><h3>搜索商品，或把已有报价放在一起比较</h3><p>自动区分标价、活动参考与实际结算价，未核实的优惠不重复扣减。</p></div>'}
 <div class="box pad"><div class="flex"><h3>在官方平台查同款</h3><small>使用上方搜索词</small></div><div class="chips">${checked(
   "sites",
 )
   .map(
     (s) => `<button class="ghost" data-visit="${s}">${label(s)} ↗</button>`,
   )
   .join("")}</div></div>`;
  bind("[data-visit]", async (el) => {
    if (!$("query").value.trim()) throw Error("请先输入商品名");
    await openShop(el.dataset.visit, "search", { q: $("query").value });
  });
  bind("[data-del]", (el) => {
    offers = offers.filter((x) => x !== list[el.dataset.del]);
    renderShop();
  });
  bind("[data-edit]", (el) => manual(list[el.dataset.edit]));
  bind("[data-open]", async (el) => {
    let o = list[el.dataset.open];
    await openShop(o.site, o.url ? "goods" : "search", {
      url: o.url,
      q: o.title,
    });
  });
  bind("[data-inspect]", async (el) => {
    let o = list[el.dataset.inspect];
    const x = await openShop(o.site, "inspect", { url: o.url });
    modal(
      "可见活动",
      `<h3>${e(x.title)}</h3><p>${e(x.spec)}　${amount(x.amount)}</p>${x.activity.map((t) => `<div class="bubble">${e(t)}</div>`).join("") || "<p>未见可核实活动</p>"}<p>页面活动只做参考，计算优惠时请先检查适用条件。</p>`,
    );
  });
  bind("[data-prepare]", (el) => prepare(list[el.dataset.prepare]));
}
$("sites").onchange = renderShop;

function manual(o = {}) {
  modal(
    "录入报价与优惠",
    `<div class="fields"><label class="wide">商品名<input id="mTitle" maxlength="100" value="${e(o.title || $("query").value)}"></label><label>平台<select id="mSite">${siteOptions(o.site || "jd")}</select></label><label>型号与规格<input id="mSpec" value="${e(o.spec || "")}" maxlength="80"></label><label class="wide">商品详情页（可选）<input id="mUrl" value="${e(o.url || "")}" placeholder="https://…"></label>
 <label>金额口径<select id="mKind"><option value="confirmed">结算页实付总额，已含运费与优惠</option><option value="estimate">商品标价，需另算运费和优惠</option></select></label><label>金额（元）<input type="number" min="0.01" step=".01" id="mPrice" value="${o.amount ? o.amount / 100 : ""}"></label>
 <label>整单净含量或件数<input id="mSize" type="number" min="0" placeholder="可选" value="${e(o.size || "")}"></label><label>单位<select id="mUnit">${Object.entries(
   {
     piece: "件",
     sheet: "抽",
     bag: "包",
     roll: "卷",
     g: "克",
     kg: "千克",
     ml: "毫升",
     l: "升",
   },
 )
   .map(
     ([v, t]) =>
       `<option value="${v}" ${o.unit === v ? "selected" : ""}>${t}</option>`,
   )
   .join("")}</select></label></div>
 <div id="coupons"><div class="fields"><label>运费（元）<input id="ship" type="number" min="0" step=".01" placeholder="包邮填 0"></label></div>
 <h3>已核实适用的优惠</h3><p class="sub">每种券最多一张。只有勾选可用的券参与试算。仅在平台确认不同类型可叠加，且门槛以优惠前金额计算时开启叠加。</p>
 <div id="couponList"></div><div class="flex"><button id="addCoupon" class="ghost">＋ 添加券</button><label><input type="checkbox" id="stack">允许跨类型叠加</label></div></div>
 <div class="panel" id="preview"></div><label><input id="fit" type="checkbox">已确认商品满足我的规格和质量要求</label>
 <div class="flex actions"><button id="saveOffer" class="primary">加入对比</button></div>`,
  );
  $("mKind").value =
    o.kind === "confirmed" || !o.kind ? "confirmed" : "estimate";
  const calc = () => {
    const base = cents($("mPrice").value);
    if (!base) throw Error("请填入有效的整单金额");
    if ($("mKind").value === "confirmed")
      return { total: base, saved: 0, chosen: [] };
    const ship = cents($("ship").value);
    if (ship == null) throw Error("请核实运费，包邮填 0");
    const cs = all(".coupon").map((el) => {
      const [check, min, cut] = el.querySelectorAll("input"),
        group = el.querySelector("select").value;
      if (check.checked && (!cents(cut.value) || cents(min.value) == null))
        throw Error("请补全所选优惠券的门槛和面额");
      return {
        group,
        ok: check.checked,
        min: cents(min.value),
        cut: cents(cut.value),
      };
    });
    return pricing.optimize(base, ship, cs, $("stack").checked);
  };
  function view() {
    $("coupons").hidden = $("mKind").value === "confirmed";
    try {
      let p = calc();
      $("preview").textContent =
        "预计实付 " +
        amount(p.total) +
        (p.saved
          ? "，抵扣 " +
            amount(p.saved) +
            "（" +
            p.chosen.map((x) => x.group + "券").join("、") +
            "）"
          : "");
    } catch (err) {
      $("preview").textContent = err.message;
    }
  }
  $("mb").oninput = view;
  on("addCoupon", () => {
    if (all(".coupon").length >= 12) return;
    const node = document.createElement("div");
    node.className = "coupon";
    node.innerHTML =
      '<label><input type="checkbox">可用</label><select><option>店铺</option><option>平台</option><option>商品</option><option>运费</option></select><input type="number" min="0" placeholder="满多少"><input type="number" min="0" placeholder="减多少"><button>×</button>';
    node.querySelector("button").onclick = () => {
      node.remove();
      view();
    };
    $("couponList").append(node);
  });
  view();
  on("saveOffer", async () => {
    const p = calc(),
      u = $("mUrl").value.trim(),
      site = $("mSite").value,
      title = $("mTitle").value.trim();
    if (!title) throw Error("请填写商品名");
    let url = "";
    if (u) {
      let x = await api("check", { url: u });
      if (x.site !== site) throw Error("平台与链接不一致");
      url = x.url;
    }
    offers = offers.filter((x) => x !== o);
    offers.push({
      title,
      site,
      url,
      associated: $("query").value.trim(),
      spec: $("mSpec").value,
      kind: $("mKind").value,
      amount: p.total,
      fit: $("fit").checked ? "符合" : "待核",
      unit: $("mUnit").value,
      size: Math.max(0, +$("mSize").value),
      condition: p.saved ? "试算抵扣 " + amount(p.saved) : "",
      preferred: o.preferred && o.url === url && o.title === title,
    });
    closeDialog();
    renderShop();
  });
}
$("modal").addEventListener("close", () => {
  $("mb").oninput = null;
});
on("manual", () => manual());
on("scan", async () => {
  const targets = permits.filter((s) => checked("sites").includes(s));
  if (!$("query").value.trim() || !targets.length)
    throw Error("请输入品名并勾选已获许可的平台");
  for (const site of targets) {
    try {
      const cards = await openShop(site, "scan", { q: $("query").value });
      offers.push(
        ...cards
          .filter((x) => !offers.some((o) => o.url === x.url))
          .map((o) => ({ ...o, associated: $("query").value.trim() })),
      );
      renderShop();
    } catch (err) {
      toast(label(site) + " · " + err.message);
    }
  }
  toast("可见卡片已加入候选，点击 AI 搜索比价进一步核验。");
});
function prepare(o) {
  modal(
    "授权操作 · " + label(o.site),
    `<strong>${e(o.title)}</strong><p>${e(o.spec)}</p><div class="tip">只尝试当前商品一件。平台若不能确认单独付款，流程会停下。请先确认默认地址正确、已关闭免密和先用后付，并在官方商品页选好规格。提交订单可能产生购买义务。</div><button class="ghost" id="claim">仅领无需附加条件的免费券</button>
 <div class="fields"><label>选中规格原文<input id="spec" value="${e(o.spec || "")}"></label><label>最高实付（含运费）<input type="number" id="cap" min="0.01" step=".01"></label></div>
 <p><label><input id="pc" type="checkbox">结算前尝试领取免费券</label></p>
 <p><label><input id="submit" type="checkbox">已核实地址与付款方式，允许创建一笔待付款订单</label></p>
 <div class="flex actions"><button class="primary" id="prepare">进入结算，停在提交前</button></div>`,
  );
  $("submit").onchange = () => {
    $("prepare").textContent = $("submit").checked
      ? "核对并尝试提交 1 件"
      : "进入结算，停在提交前";
  };
  on("claim", async () =>
    toast((await openShop(o.site, "claim", { url: o.url })).message),
  );
  on("prepare", async () => {
    const res = await openShop(o.site, "prepare", {
      url: o.url,
      spec: $("spec").value,
      cap: $("cap").value,
      submit: $("submit").checked,
      claim: $("pc").checked,
    });
    modal("平台操作结果", "<p>" + e(res.message) + "</p>");
  });
}
async function init() {
  let d;
  try {
    d = await api("info");
  } catch (err) {
    $("alert").textContent = err.message;
    $("alert").hidden = false;
    d = {
      sites: Object.fromEntries(
        [
          "立创商城",
          "云汉芯城",
          "京东",
          "淘宝",
          "天猫",
          "拼多多",
          "抖音商城",
          "苏宁易购",
          "唯品会",
        ].map((name, i) => [
          ["lc", "ic", "jd", "tb", "tm", "pdd", "dy", "sn", "vip"][i],
          { name },
        ]),
      ),
      permits: [],
      error: err.message,
    };
  }
  platforms = d.sites;
  permits = d.permits;
  sample = d.sample;
  $("sample").hidden = !sample;
  $("connection").textContent = d.error
    ? "Codex 未连接"
    : "GPT-6.3 Astra · ChatGPT";
  $("connection").classList.toggle("off", !!d.error);
  if (d.error) {
    $("alert").hidden = false;
    $("alert").textContent = d.error;
  }
  $("accountInfo").textContent =
    d.error ||
    "已检测到 ChatGPT 登录。工具调用本机 Codex 的 gpt-6.3-astra，使用账号额度，不回退到 API Key。";
  $("sites").innerHTML = boxes(Object.keys(platforms), [
    "jd",
    "tb",
    "tm",
    "pdd",
    "dy",
    "sn",
    "vip",
  ]);
  accounts();
  renderShop();
  if (sample) loadBoard(sample);
  else renderBoard();
  if (token) {
    setInterval(() => api("ping").catch(() => {}), 30000);
    const s = await api("status");
    if (s.status === "running") {
      job = s.mode;
      $("job").hidden = false;
      poll();
    }
  }
}
init();
