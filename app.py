"""选价 · 仅绑定本机的桌面应用。"""

import base64
import copy
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import astra
import bom
import hub
import jlc
import stock
from catalog import SITES, detail, money, short
from shop import DATA, Browser

jlc.restore()
BASE = Path(__file__).resolve().parent
STATIC = {
    "/": "index.html",
    "/app.js": "app.js",
    "/compare.js": "compare.js",
    "/ui.css": "ui.css",
    "/logo.svg": "logo.svg",
    "/cost.js": "cost.js",
}
MIMES = {
    "html": "text/html; charset=utf-8",
    "css": "text/css; charset=utf-8",
    "js": "text/javascript; charset=utf-8",
    "svg": "image/svg+xml",
}
lock = threading.RLock()
browser = Browser()
token = secrets.token_urlsafe(32)
state = {"status": "idle"}
cache = {}
last_seen = time.monotonic()
closing = False
cancel = threading.Event()


def progress(msg):
    with lock:
        state["progress"] = msg


def public_preview(ev, sites, keywords=()):
    unique = set()
    items = []
    for x in ev:
        site, sku, u = detail(x.get("url"))
        if site not in sites or u in unique:
            continue
        if keywords and not any(
            bom.norm(word) in bom.norm(x.get("title")) for word in keywords
        ):
            continue
        unique.add(u)
        items.append(dict(site=site, url=u, title=short(x.get("title"), 65)))
    with lock:
        state.update(links=items[:12])


def safeinput(t, length=120):
    s = short(t, length)
    if re.search(
        r"(?<!\d)1[3-9]\d{9}(?!\d)|验证码|密码[:：]|收件人|收货地址|[a-zA-Z0-9._%+-]+@[\w.]+|(?:cookie|access_token|token|password)=",
        s,
        re.I,
    ):
        raise ValueError("请移除手机号、收货信息、验证码或登录凭据")
    return s


def validate_doc(data):
    rows = data.get("rows") or []
    if not 1 <= len(rows) <= 2000:
        raise ValueError("请先导入物料表")
    clean = []
    for index, r in enumerate(rows, 1):
        v = {
            k: safeinput(r.get(k), 140) for k in ("name", "mpn", "code", "pkg", "brand")
        }
        refs = short(r.get("refs"), 260)
        v.update(
            qty=max(0, min(int(r.get("qty", 0)), 1000000)),
            id=index,
            flags=[safeinput(x, 20) for x in r.get("flags", [])][:8],
            refs=refs
            if re.fullmatch(r"(?i)(?:[a-z]{1,6}\d{1,5}(?:_\d{1,4})?[\s,;，]*)+", refs)
            else "",
        )
        clean.append(v)
    return clean


def hardware_prices(rows, audit, sites, update):
    values = []
    if "lc" in sites and jlc.enabled():
        values.extend(jlc.batch(rows, cancel, update))
    if "ic" in sites and not cancel.is_set():
        try:
            values.extend(stock.lookup(rows, audit, cancel, update))
        except Exception:
            pass
    return values


def research(data):
    mode = data.get("mode")
    sites = [s for s in SITES if s in data.get("sites", [])]
    need = safeinput(data.get("need"), 260)
    if not sites:
        raise ValueError("至少选择一个平台")
    key = hashlib.sha256(
        json.dumps(
            {k: v for k, v in data.items() if k != "refresh"}, sort_keys=True
        ).encode()
    ).hexdigest()
    if (
        not data.get("refresh")
        and key in cache
        and time.monotonic() - cache[key][0] < 600
    ):
        return dict(cache[key][1], cached=True)
    if mode == "stock":
        audit = [
            dict(
                row=int(x.get("row")),
                choice=safeinput(x.get("choice")),
                verdict=short(x.get("verdict")),
            )
            for x in data.get("lines", [])
        ]
        quotes = hardware_prices(validate_doc(data), audit, sites, progress)
        return dict(autoQuotes=quotes)
    if mode == "bom":
        started = time.monotonic()
        rows = validate_doc(data)
        quotes = []
        for o in data.get("quotes", [])[:400]:
            if (
                o.get("site") in sites
                and not o.get("disabled")
                and re.fullmatch(r"\d{1,7}(?:\.\d{1,8})?", str(o.get("price")))
            ):
                quotes.append(
                    dict(
                        row=int(o["row"]),
                        site=SITES[o["site"]][0],
                        price=str(o["price"]),
                        min=int(o["min"]),
                        step=int(o["step"]),
                        url=detail(o.get("url"))[2],
                        remark=safeinput(o.get("remark"), 62),
                        tiers=[
                            [int(k), str(v)]
                            for k, v in o.get("tiers", [])[:12]
                            if re.fullmatch(r"\d{1,7}(?:\.\d{1,8})?", str(v))
                        ],
                    )
                )
        result = dict(
            lines=[],
            advice="",
            risks="",
            sourceCount=0,
            seconds=0,
            rounds=0,
            usage={},
            autoQuotes=[],
        )
        for start in range(0, len(rows), 20):
            if cancel.is_set():
                raise ValueError("已停止后续核验")
            part = rows[start : start + 20]
            subset = [o for o in quotes if o["row"] in {r["id"] for r in part}]

            def update(msg):
                progress(f"第 {start + 1}–{start + len(part)} 行 · " + msg)

            if "ic" in sites or "lc" in sites:
                fresh = hardware_prices(part, [], sites, update)
                result["autoQuotes"] += fresh
                for x in fresh:
                    if not x["disabled"]:
                        subset = [
                            o
                            for o in subset
                            if o["url"] != x["url"] or o["row"] != x["row"]
                        ]
                        subset.append({**x, "site": SITES[x["site"]][0]})
                with lock:
                    state["prices"] = [dict(o) for o in result["autoQuotes"]]
            if cancel.is_set():
                raise ValueError("已停止核验")
            task = bom.model_task(
                part, safeinput(data.get("desc"), 380), sites, subset, need
            )
            words = [
                r["mpn"] or r["name"]
                for r in part
                if len(bom.norm(r["mpn"] or r["name"])) >= 4
            ]
            v = astra.run(
                "",
                [],
                None,
                None,
                True,
                cancel,
                update,
                lambda ev: public_preview(ev, sites, words),
                task,
            )
            result["lines"] += v["lines"]
            result["autoQuotes"] += v.get("autoQuotes", [])
            result["advice"] += v["advice"] + "\n"
            result["risks"] += v["risks"] + "\n"
            for k in ("seconds", "sourceCount", "rounds"):
                result[k] += v[k]
            for k, n in v["usage"].items():
                if isinstance(n, int):
                    result["usage"][k] = result["usage"].get(k, 0) + n
            result["checked"] = v["checked"]
            result["seconds"] = round(time.monotonic() - started, 1)
            with lock:
                state["partial"] = copy.deepcopy(result)
    else:
        q = safeinput(data.get("q"), 98)
        if not q:
            raise ValueError("请写下要找的商品")
        if "://" in q:
            if not detail(q)[2]:
                raise ValueError("请使用完整商品详情页链接或改用品名")
            q = detail(q)[2]
        inputs = []
        for item in data.get("inputs", [])[:15]:
            if item.get("site") in sites:
                inputs.append(
                    dict(
                        site=SITES[item["site"]][0],
                        title=safeinput(item.get("title")),
                        spec=safeinput(item.get("spec")),
                        amount_cents=item.get("amount")
                        if isinstance(item.get("amount"), int)
                        else None,
                        url=detail(item.get("url"))[2],
                    )
                )
        words = re.findall(r"(?i)[a-z]+\d[\w-]*", q, re.ASCII)
        part = stock.component_request(q)
        with ThreadPoolExecutor(max_workers=2) as pool:
            official = (
                pool.submit(jlc.single, q, part)
                if "lc" in sites and jlc.enabled()
                else None
            )
            extra = (
                pool.submit(stock.lookup, [part], [], cancel, progress)
                if part and "ic" in sites
                else None
            )
            result = astra.run(
                q,
                sites,
                need,
                inputs,
                bool(data.get("deep")),
                cancel,
                progress,
                lambda ev: public_preview(ev, sites, words),
            )
            sources = []
            for site, task in (("lc", official), ("ic", extra)):
                if not task or cancel.is_set():
                    continue
                try:
                    fresh = (
                        task.result()
                        if site == "lc"
                        else stock.retail_offer(part, task.result())
                    )
                except Exception:
                    continue
                if not fresh:
                    continue
                if re.sub(r"预算上限 ¥[0-9.]+", "", need).strip():
                    fresh["fit"] = "待核"
                for candidate in result["items"]:
                    if candidate["url"] == fresh["url"]:
                        if candidate.get("fit") == "排除":
                            fresh["fit"] = "排除"
                        fresh["preferred"] = candidate.get("preferred", False)
                        break
                result["items"] = [fresh] + [
                    v for v in result["items"] if v["url"] != fresh["url"]
                ]
                sources.append("嘉立创 API" if site == "lc" else "云汉公开库存")
            result["extraSource"] = "、".join(sources)
    if cancel.is_set():
        raise ValueError("已取消查询")
    if len(cache) >= 8:
        cache.pop(next(iter(cache)))
    cache[key] = (time.monotonic(), copy.deepcopy(result))
    return result


def job(data):
    try:
        result = research(data)
        with lock:
            state.update(status="done", result=result)
    except Exception as e:
        msg = (
            str(e)
            if isinstance(e, ValueError) and len(str(e)) < 135
            else "本次查询未完成，请检查 Codex、网络或输入格式。"
        )
        with lock:
            state.update(status="error", message=msg)


def saved_selection():
    path = DATA / "selection.json"
    if not path.is_file() or path.stat().st_size > 100000:
        return None
    try:
        r = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(r, dict) or not r.get("items"):
            return None
        # 只读本机的选购记录。所有金额固定为参考价，商品链接必须匹配对应平台。
        items = []
        for raw in r["items"][:12]:
            site, _, url = detail(raw.get("url"))
            if not url or site != raw.get("site") or site not in SITES:
                continue
            item = {
                k: short(raw.get(k), 160)
                for k in ("title", "spec", "note", "day", "condition")
            }
            item.update(
                site=site,
                url=url,
                amount=money(raw.get("price")),
                source=raw.get("source") if isinstance(raw.get("source"), str) else "",
                fit="待核",
                kind="reference",
                preferred=bool(raw.get("preferred")),
            )
            items.append(item)
        if not items:
            return None
        return dict(
            title=short(r.get("title"), 85),
            checked=short(r.get("checked"), 30),
            items=items,
            advice=short(r.get("advice"), 220),
            limits=short(r.get("limits"), 230),
            saved=True,
            findings=[
                dict(
                    topic=short(f.get("topic"), 18),
                    text=short(f.get("text"), 200),
                    source=short(f.get("source"), 320),
                )
                for f in r.get("findings", [])[:7]
            ],
        )
    except (ValueError, OSError, TypeError, KeyError, AttributeError):
        return None


def action(data):
    global last_seen, closing, cancel
    last_seen = time.monotonic()
    op = data.get("op")
    if op == "info":
        try:
            astra.account()
            error = ""
        except ValueError as e:
            error = str(e)
        sample = bom.sample()
        if sample and (BASE / "local/review.json").is_file():
            sample["analysis"] = json.loads(
                (BASE / "local/review.json").read_text(encoding="utf-8")
            )
        return dict(
            sites={k: dict(name=v[0], cart=bool(v[3])) for k, v in SITES.items()},
            model=astra.MODEL,
            jlc=jlc.status(),
            selection=saved_selection(),
            showSelection="--selection" in sys.argv,
            error=error,
            sample=sample,
            permits=sorted(browser.permits),
        )
    if op == "smtInfo":
        return jlc.smt(short(data.get("code"), 20).upper())
    if op == "jlcVerify":
        try:
            res = jlc.verify()
            cache.clear()
            return res
        except jlc.JlcError:
            return jlc.status()
    if op == "jlcSave":
        value = jlc.save(data.get("credentials"))
        cache.clear()
        return value
    if op == "jlcStatus":
        return jlc.status()
    if op == "status":
        with lock:
            return copy.deepcopy(state)
    if op == "ping":
        return True
    if op == "close":
        cancel.set()
        closing = True
        return True
    if op == "cancel":
        cancel.set()
        return True
    if op == "start":
        with lock:
            if state["status"] == "running":
                raise ValueError("当前查询尚未结束")
            if data.get("mode") not in ("shop", "bom", "stock"):
                raise ValueError("任务类型无效")
            cancel = threading.Event()
            state.clear()
            state.update(
                status="running",
                progress="正在准备核价清单",
                started=time.time(),
                mode=data.get("mode"),
            )
            threading.Thread(target=job, args=(data,), daemon=True).start()
        return True
    if op == "check":
        site, _, url = detail(data.get("url"))
        if not url:
            raise ValueError("请粘贴完整的平台商品页地址，不支持短链、支付页或未知域名")
        return {"url": url, "site": site}
    if op == "import":
        try:
            doc = (
                base64.b64decode(data["file"], validate=True)
                if "file" in data
                else data["paste"]
            )
        except Exception:
            raise ValueError("文件读取失败")
        return {
            "title": short(data.get("name"), 80) or "我的物料表",
            "rows": bom.parse(doc),
            "quotes": [],
        }
    if op in ("project", "find"):
        return hub.look(short(data.get("q"), 350), op == "find")
    if op == "sites":
        a = data.get("allowed", [])
        if not isinstance(a, list) or "lc" in a or "ic" in a:
            raise ValueError("元件商城只提供采购入口和核价")
        return browser.call("permit", allowed=a)
    if op == "browser":
        kind = data.get("kind")
        site = data.get("site")
        if kind not in (
            "home",
            "goods",
            "cart",
            "search",
            "inspect",
            "claim",
            "prepare",
            "scan",
        ):
            raise ValueError("无效操作")
        return browser.call(
            kind,
            site=site,
            url=data.get("url"),
            query=safeinput(data.get("q"), 96),
            spec=short(data.get("spec"), 80),
            cap=money(data.get("cap")),
            submit=data.get("submit") is True,
            claim=data.get("claim") is True,
        )
    raise ValueError("未知请求")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, mime="application/json; charset=utf-8"):
        if isinstance(data, bytes):
            body = data
        else:
            body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def host_ok(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.host_ok() or self.path not in STATIC:
            return self.reply(404, {})
        f = BASE / "ui" / STATIC[self.path]
        self.reply(200, f.read_bytes(), MIMES[f.suffix[1:]])

    def do_POST(self):
        if (
            self.path != "/api"
            or not self.host_ok()
            or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
            or not secrets.compare_digest(
                self.headers.get("X-XuanJia", "").encode(), token.encode()
            )
            or self.headers.get_content_type() != "application/json"
        ):
            return self.reply(403, {})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 1 <= n <= 8500000:
                raise ValueError("请求过大")
            d = json.loads(self.rfile.read(n))
            return self.reply(200, {"value": action(d)})
        except ValueError as e:
            self.reply(400, {"error": short(str(e), 160)})
        except Exception:
            self.reply(400, {"error": "读取失败，请确认文件、网络或浏览器状态。"})


def launch(url):
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        b = Path(os.environ.get(root, "")) / "Microsoft/Edge/Application/msedge.exe"
        if b.is_file():
            subprocess.Popen(
                [
                    str(b),
                    "--app=" + url,
                    "--window-size=1340,910",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--user-data-dir=" + str(DATA / "Console"),
                    "--disable-sync",
                ],
                creationflags=astra.HIDE,
            )
            return
    webbrowser.open_new(url)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    addr = f"http://127.0.0.1:{server.server_port}/#{token}"
    if "--self-test" in sys.argv:
        from playwright.sync_api import sync_playwright

        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                ctx = pw.chromium.launch(headless=True, channel="msedge")
                page = ctx.new_page()
                page.goto(addr)
                page.wait_for_function(
                    "()=>document.querySelectorAll('.account').length===9",
                    timeout=24000,
                )
                if "ChatGPT" not in page.locator("#connection").inner_text():
                    raise RuntimeError("ChatGPT login unavailable")
                page.locator('[data-tab="shop"]').click()
                page.locator("#manual").click()
                page.locator("#mTitle").fill("self-test")
                page.locator("#mPrice").fill("5")
                page.locator("#fit").check()
                page.locator("#saveOffer").click()
                page.locator(".pick").wait_for(timeout=5000)
                ctx.close()
        finally:
            server.shutdown()
            server.server_close()
            browser.call("close")
        return
    launch(addr)
    try:
        while not closing and (
            time.monotonic() - last_seen < 180 or state["status"] == "running"
        ):
            server.handle_request()
    finally:
        server.server_close()
        cancel.set()
        try:
            browser.call("close")
        except Exception:
            pass


if __name__ == "__main__":
    main()
