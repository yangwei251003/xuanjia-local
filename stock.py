"""ICkey 的公开型号查询，参见 www.ickey.cn/llms.txt。无登录、无交易。"""

import datetime as dt
import re
import threading
import time
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlsplit

from catalog import detail, entry, short

guard = threading.Lock()
_last = 0.0
READ = r"""()=>Array.from(document.querySelectorAll('article.site-product-item')).filter(e=>e.getClientRects().length).slice(0,25).map(el=>{
 const a=el.querySelector('a[href*="/detail/"]')
 return {url:a?.href,model:a?.innerText.trim(),text:el.innerText.slice(0,1850)}
})"""


def sku(s):
    return str(s).strip().upper()


def key(r, a=None):
    if r.get("mpn"):
        mpn = sku(r["mpn"])
        if re.fullmatch(r"(?=.*\d)[A-Z0-9#+()./_-]{4,58}", mpn):
            return mpn
    if a and a.get("verdict") != "排除":
        candidates = re.findall(
            r"(?<![A-Za-z0-9])[a-zA-Z0-9]+(?:[.\-_][a-zA-Z0-9]+)*", a.get("choice", "")
        )
        for v in sorted(candidates, key=len, reverse=True):
            if (
                len(v) >= 6
                and re.search(r"[A-Za-z]", v)
                and re.search(r"\d", v)
                and not re.fullmatch(r"(?i)(?:C\d+|[RSCL]?\d{4}|SOP-\d+|TYPE[C-].*)", v)
            ):
                return sku(v)
    return ""


def card(r, mpn, data):
    if sku(data.get("model", "")) != mpn:
        return
    site, _, url = detail(data.get("url"))
    if site != "ic":
        return
    raw = data.get("text") or ""
    t = re.sub(r"[\s,，]+", "", raw)

    def find(rule):
        v = re.search(rule, t)
        return v[1] if v else ""

    stock = find(r"库存[:：](\d{1,10})(?!\d)")
    moq = find(r"起订量[:：](\d{1,8})(?!\d)")
    step = find(r"增量[:：](\d{1,8})(?!\d)")
    brand = find(r"厂牌[:：](.{1,55}?)(?:封装|描述|分类|库存)[:：]")
    pkg = find(r"封装[:：](.{1,48}?)(?:描述|复制|库存|厂牌)[:：]?")
    tiers = []
    for n, unit in re.findall(
        r"(\d{1,8})\s*\+\s*(?:\$\s*[\d.]+\s*)?[¥￥]\s*(\d{1,6}(?:\.\d{1,8})?)(?![.\d])",
        raw.replace(",", ""),
    ):
        if float(unit) > 0 and (not tiers or int(n) > tiers[-1][0]):
            tiers.append([int(n), unit])
    if (
        not (stock and moq and step and tiers)
        or int(moq) < 1
        or int(step) < 1
        or int(stock) < int(moq)
        or tiers[0][0] > int(moq)
    ):
        return
    manufacturer = sku(re.split(r"[/(（]", r.get("brand", ""))[0])
    aliases = {
        "AMS": ["ADVANCEDMONOLITHICSYSTEMS", "AMS"],
        "WCH": ["WCH", "南京沁恒"],
        "HRE": ["HRE", "芯声"],
        "R+O": ["R+O", "宏嘉诚"],
        "TI": ["TI", "TEXASINSTRUMENTS"],
    }
    brand_ok = bool(manufacturer) and any(
        k
        and (k in re.split(r"[/()（）]", sku(brand)) or len(k) > 3 and k in sku(brand))
        for k in aliases.get(manufacturer, [manufacturer])
    )
    footprint = sku(r.get("pkg", "")).split("_L")[0]
    package_ok = bool(footprint and pkg) and (
        footprint == sku(pkg)
        or footprint in ("R0603", "C0603", "R0402", "C0402", "C0805", "R0805")
        and footprint[1:] == sku(pkg)
    )
    verified = bool(
        sku(r.get("mpn", "")) == mpn and brand_ok and package_ok and not r.get("flags")
    )
    return dict(
        row=r["id"],
        site="ic",
        url=url,
        min=int(moq),
        stock=int(stock),
        step=int(step),
        tiers=tiers,
        price=tiers[0][1],
        disabled=not verified,
        automatic=True,
        remark=short(
            f"{mpn} · {brand or '厂牌待核'} · {pkg or '封装待核'} · 库存 {stock} · {dt.datetime.now():%m-%d %H:%M}",
            115,
        ),
    )


def component_request(query):
    """只解析明确的厂牌、料号、封装和件数，跳过套件、模组等模糊需求。"""
    match = re.fullmatch(
        r"(WCH|南京沁恒|沁恒|AMS|HRE|TI)\s+([A-Z][A-Z0-9._-]{3,49})\s+"
        r"([A-Z]{2,10}-\d{1,4})(?:\s+([1-9]\d{0,5})\s*[件个片])?",
        sku(query),
    )
    if not match:
        return None
    brand, model, package, quantity = match.groups()
    if "沁恒" in brand:
        brand = "WCH"
    row = dict(id=1, mpn=model, brand=brand, pkg=package, qty=int(quantity or 1))
    return row if key(row) else None


def retail_offer(row, quotes):
    """单品页只用满足确切数量、起购量、增量及现货要求的同型号报价。"""
    eligible = []
    n = row["qty"]
    for q in quotes:
        if (
            q.get("disabled", True)
            or q["row"] != row["id"]
            or n < q["min"]
            or (n - q["min"]) % q["step"]
            or q["stock"] < n
        ):
            continue
        tier = max(((k, p) for k, p in q["tiers"] if k <= n), default=None)
        if tier:
            eligible.append((Decimal(tier[1]), q))
    if not eligible:
        return
    price, quote = min(eligible, key=lambda pair: pair[0])
    total = int((price * n * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if not 0 < total <= 100000000:
        return
    return dict(
        site="ic",
        title=f"{row['brand']} {row['mpn']}",
        spec=f"{row['pkg']} · {n} 件",
        url=quote["url"],
        source=quote["url"],
        priceSource=quote["url"],
        kind="page",
        amount=total,
        unitPrice=str(price),
        unit="piece",
        size=n,
        proof=f"{quote['remark']} · 单价 ¥{price}，起购 {quote['min']} 件",
        fit="符合",
        day=dt.date.today().isoformat(),
        note="取已读取的同款现货中满足件数的最低标价，未含运费。",
    )


def lookup(rows, lines, cancel, update, each=None, limit=80):
    global _last
    by = {x["row"]: x for x in lines}
    pairs = [(r, key(r, by.get(r["id"]))) for r in rows]
    pairs = [(r, k) for r, k in pairs if k]
    if not pairs:
        return []
    quotes = []
    seen = set()
    failures = 0
    if not guard.acquire(timeout=1):
        return []
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            b = pw.chromium.launch(
                headless=True, channel="msedge", chromium_sandbox=True
            )
            try:
                p = b.new_page(accept_downloads=False)
                for r, mpn in pairs:
                    if cancel.is_set() or len(seen) >= limit or failures >= 3:
                        break
                    if mpn in seen:
                        continue
                    seen.add(mpn)
                    update(
                        f"云汉芯城 · 正在核价 {mpn}（{len(seen)}/{len(set(k for _, k in pairs))}）"
                    )
                    if cancel.wait(max(0, 1.3 - time.monotonic() + _last)):
                        break
                    _last = time.monotonic()
                    try:
                        response = p.goto(
                            entry("ic", "search", mpn),
                            wait_until="domcontentloaded",
                            timeout=13000,
                        )
                        if (
                            not response
                            or response.status in (401, 403, 429)
                            or urlsplit(p.url).hostname != "search.ickey.cn"
                        ):
                            break
                        try:
                            p.wait_for_function(
                                """m=>Array.from(document.querySelectorAll('article.site-product-item a[href*="/detail/"]')).some(a=>a.innerText.trim().toUpperCase()===m)||document.body.innerText.includes('没有找到')""",
                                arg=mpn,
                                timeout=6000,
                            )
                        except Exception:
                            pass
                        if re.search(
                            "安全验证|拖动滑块|请完成验证|人机验证",
                            p.locator("body").inner_text()[:1700],
                        ):
                            break
                        try:
                            p.wait_for_function(
                                r"""()=>{const x=document.body.innerText.match(/相关的结果约\s*([\d,]+)条/);return x&&document.querySelectorAll('article.site-product-item').length>=Math.min(15,Number(x[1].replaceAll(',','')))}""",
                                timeout=1800,
                            )
                        except Exception:
                            pass
                        records = p.evaluate(READ)
                        for row, k in pairs:
                            if k != mpn:
                                continue
                            for rec in records:
                                quote = card(row, mpn, rec)
                                if quote and not any(
                                    x["url"] == quote["url"] and row["id"] == x["row"]
                                    for x in quotes
                                ):
                                    quotes.append(quote)
                                    if each:
                                        each(quote)
                        failures = 0
                    except Exception:
                        failures += 1
            finally:
                b.close()
    finally:
        guard.release()
    return quotes
