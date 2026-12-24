"""专用浏览器。模型没有浏览器控制权，操作只接受本地用户界面发起的固定动作。"""

import concurrent.futures
import os
import queue
import re
import threading
from pathlib import Path
from urllib.parse import urlsplit

from catalog import SITES, detail, entry, link, money, short

DATA = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "XuanJia"
BLOCK = re.compile(
    r"短信验证|完成验证|请先登录|请登录后|安全验证|滑动验证|访问异常|操作频繁|扫码登录|登录后查看|请拖动滑块|暂时无法访问|请完成拼图"
)
DANGER = re.compile(
    r"免密|自动扣|代扣|先用后付|先享后付|先买后付|先享再付|先用再付|白条支付|信用购|零元下单|0元下单|货到付款|先试后付|一键购|订阅|续费|分期付款|开通会员|立即支付|确认支付|直接支付|提交并支付|极速支付|免确认|无需支付|0元购|拼团|发起拼单|定金|预售|预约抢购"
)
FEE = re.compile(
    r"积分|兑换|会员|充值|订阅|开通|拼团|邀请|分享|授权|付费|支付|续费|卡包授权|签到|抽奖|关注|同意|试用|入会|购买|元购|抢券|已过期|已领取|开卡"
)
CHECKOUT = {
    "jd": {"trade.jd.com", "trade.m.jd.com"},
    "tb": {"buy.taobao.com"},
    "tm": {"buy.tmall.com", "buy.taobao.com"},
    "sn": {"order.suning.com", "shopping.suning.com"},
    "vip": {"checkout.vip.com"},
}


def clean(s, n=96):
    t = short(s, n)
    if re.search(r"收货|手机号|联系人|所在地址|订单号|身份证|账户|[0-9]{11}", t):
        return ""
    return t


def normalize(t):
    return re.sub(r"\s+", "", t).lower()


def review_order(site, product, cap, state):
    """在本地复核，不允许模型或普通网页指定动作、支付方式、收款人或金额。"""
    url = urlsplit(link(state.get("url")))
    if url.hostname not in CHECKOUT.get(site, set()):
        return "当前不是受支持的订单确认页"
    text = normalize(state.get("text", ""))
    if BLOCK.search(text) or DANGER.search(text):
        return "有验证、免密、先用后付或其他风险选项"
    if not re.search(
        r"提交订单后(?:需|请|需要)?(?:另行|手动|自行|前往收银台)(?:完成)?付款|提交后订单为待付款|提交订单后请手动支付",
        text,
    ):
        return "平台没有明确说明提交后仍需手动付款"
    if not re.search(r"共(?:计)?1件(?:商品)?", text) or re.search(
        r"共(?:计)?(?:[2-9]|\d{2,})件", text
    ):
        return "无法确认只包含一件商品"
    if not product or state.get("goods") != [product]:
        return "商品链接与结算清单不一致"
    totals = re.findall(
        r"(?:应付总额|应付金额|实付款|合计应付|应付总计)[:：]?[¥￥](\d+(?:\.\d{1,2})?)(?![\d.])",
        text,
    )
    if len(totals) != 1 or not money(totals[0]) or money(totals[0]) > cap:
        return "总金额不唯一、无效或超过授权上限"
    if not state.get("spec") or normalize(state["spec"]) not in text:
        return "结算规格未能核对"
    return ""


DOM = r"""
()=>{
const visible=e=>!!(e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&e.getBoundingClientRect().width>0);
const val=(e,n=120)=>(e?.innerText||e?.getAttribute('content')||'').replace(/\s+/g,' ').trim().slice(0,n)
const first=s=>[...document.querySelectorAll(s)].filter(visible).map(e=>val(e)).find(Boolean)||''
const anchors=[...document.querySelectorAll('a[href]')].filter(visible);
const title=first('.sku-name,h1,[class*="Title--"],[class*="item-title"],[class*="product-title"],.proinfo-title')||document.title;
const prices=[...document.querySelectorAll('.p-price .price,.p-price .p-price,.main-price,.price-now,.price-current,[class*="Price--"],[class*="priceText"],[class*="priceOrigin"],.price-box .price,.price-sale,#priceDom')].filter(visible).map(e=>val(e,40)).slice(0,8);
const txt=document.body?.innerText||'';
const offers=txt.split('\n').filter(t=>/满.{0,10}减|领券|优惠券|每满|跨店满|促销|活动价|券后|包邮|运费/.test(t)&&t.length<78).slice(0,8);
const selected=[...document.querySelectorAll('[aria-checked="true"],.sku .selected,.choose-attrs .selected,[class*="sku"] [class*="selected"],[class*="sku"] [class*="Selected"]')].filter(visible).map(e=>val(e,48)).filter(Boolean).slice(0,6);
return {title,prices,offers,selected,head:txt.slice(0,2000),urls:anchors.slice(0,250).map(e=>e.href)}
}"""
CARDS = r"""
()=>Array.from(document.querySelectorAll('a[href]')).filter(a=>a.getClientRects().length&&/item\.jd|item\.taobao|detail\.tmall|goods.*\.html|jinritemai|product\.suning|detail\.vip|vip\.com\/detail/.test(a.href)).slice(0,90).map(a=>{
 const box=a.closest('li.gl-item,li.item-wrap,[class*="doubleCard"],[class*="itemWrapper"],[class*="goods-item"],[class*="product-box"],[class*="productItem"],[data-sku]')||a
 const t=(a.getAttribute('title')||a.querySelector('img')?.alt||box.querySelector('.p-name,[class*="title"],[class*="Title"]')?.innerText||a.innerText||'').trim()
 const price=box.querySelector('.p-price,[class*="price"],[class*="Price"]')
 return {url:a.href,title:t.slice(0,100),price:(price?.innerText||'').slice(0,42),hint:(box.innerText||'').split('\n').filter(t=>/减|券|包邮|满/.test(t)).slice(0,2).join(' ').slice(0,60)}
})"""


def page_money(values):
    prices = set()
    for v in values:
        m = re.fullmatch(
            r"(?:售价|现价|价格)?[：:]?[¥￥]?\s*(\d{1,7}(?:\.\d{1,2})?)元?",
            re.sub(r"\s+", "", v),
        )
        if m and money(m[1]):
            prices.add(money(m[1]))
    return prices.pop() if len(prices) == 1 else None


def allow_coupon(caption, context):
    if caption not in ("免费领取", "领取", "立即领取", "领券", "领取优惠券"):
        return False
    if not (5 <= len(context) <= 125) or FEE.search(context):
        return False
    return bool(
        re.search(r"免费领取|免费领券", context)
        and re.search(r"优惠券|满\s*\d+.{0,5}减|店铺券|无门槛|商品券", context)
    )


class Browser:
    def __init__(self, folder=None):
        self.directory = folder or DATA / "ShoppingBrowser"
        self.q = queue.Queue()
        self.last = {}
        self.ctx = None
        self.pw = None
        self.permits = set()
        self.attempted = set()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def call(self, op, **kw):
        future = concurrent.futures.Future()
        self.q.put((future, op, kw))
        return future.result(timeout=90)

    def _loop(self):
        while True:
            try:
                f, op, kw = self.q.get(timeout=0.35)
            except queue.Empty:
                if self.ctx:
                    try:
                        self.ctx.pages[0].wait_for_timeout(10)
                    except Exception:
                        pass
                continue
            try:
                if op == "close":
                    if self.ctx:
                        self.ctx.close()
                    if self.pw:
                        self.pw.stop()
                    f.set_result(True)
                    return
                f.set_result(self._dispatch(op, **kw))
            except Exception as e:
                f.set_exception(
                    e
                    if isinstance(e, ValueError)
                    else ValueError(
                        "浏览器未能完成操作，请核对页面、登录状态和网络。已停止，不会重试。"
                    )
                )

    def _open(self):
        if self.ctx and self.ctx.browser and self.ctx.browser.is_connected():
            return
        from playwright.sync_api import sync_playwright

        self.directory.mkdir(exist_ok=True, parents=True)
        if not self.pw:
            self.pw = sync_playwright().start()
        self.last = {}
        for channel in ("msedge", "chrome", None):
            try:
                self.ctx = self.pw.chromium.launch_persistent_context(
                    str(self.directory),
                    channel=channel,
                    headless=False,
                    chromium_sandbox=True,
                    no_viewport=True,
                    accept_downloads=False,
                    args=[
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--disable-sync",
                        "--disable-features=msEdgeShoppingAssistant",
                    ],
                )
                self.ctx.set_default_timeout(3000)
                return
            except Exception:
                continue
        raise ValueError("购物浏览器被占用或不可用，请关闭上次打开的专用窗口后重试。")

    def _tab(self, site, url, focus=True):
        self._open()
        p = (
            next(
                (
                    p
                    for p in self.ctx.pages
                    if p.url in ("about:blank", "edge://newtab/", "chrome://newtab/")
                ),
                None,
            )
            or self.ctx.new_page()
        )
        self.last[site] = p
        p.goto(url, wait_until="commit", timeout=18000)
        if focus:
            p.bring_to_front()
        return p

    def _product(self, site, url):
        if not url or detail(url)[0] != site:
            raise ValueError("请先核对商品详情链接")
        p = self.last.get(site)
        if not p or p.is_closed() or detail(p.url)[2] != url:
            p = self._tab(site, url)
        p.wait_for_load_state("domcontentloaded", timeout=14000)
        if detail(p.url)[2] != url:
            raise ValueError("发生跳转，请检查登录、规格与商品编号")
        return p

    def _dispatch(
        self,
        op,
        site=None,
        url="",
        query="",
        allowed=None,
        cap=0,
        spec="",
        submit=False,
        claim=False,
        **kw,
    ):
        if op == "permit":
            self.permits = set(s for s in allowed if s in SITES)
            return sorted(self.permits)
        if site not in SITES:
            raise ValueError("请选择平台")
        if op in ("home", "cart", "search", "goods"):
            address = detail(url)[2] if op == "goods" else entry(site, op, query)
            if not address or (op == "goods" and detail(address)[0] != site):
                raise ValueError("未识别的商品链接")
            self._tab(site, address)
            return {"message": "已在专用浏览器打开，请在平台内完成登录或验证。"}
        if site not in self.permits:
            raise ValueError("未启用该平台的授权操作，可使用官方页面和手动核价。")
        if op == "scan":
            p = self._tab(site, entry(site, "search", query), False)
            p.wait_for_load_state("domcontentloaded", timeout=15000)
            if (
                urlsplit(p.url).hostname
                != urlsplit(entry(site, "search", query)).hostname
            ):
                raise ValueError("登录或验证后请重新搜索")
            try:
                p.wait_for_function(
                    "()=>document.querySelectorAll('a[href] img').length>4",
                    timeout=4600,
                )
            except Exception:
                pass
            if BLOCK.search(p.locator("body").inner_text()[:1500]):
                raise ValueError("请在专用浏览器完成登录或验证")
            rows = []
            seen = set()
            for c in p.evaluate(CARDS):
                ss, _, u = detail(c["url"])
                title = clean(c["title"])
                if ss != site or not title or u in seen:
                    continue
                seen.add(u)
                rows.append(
                    dict(
                        site=site,
                        title=title,
                        url=u,
                        source=u,
                        amount=page_money([c["price"]]),
                        fit="待核",
                        kind="page",
                        condition=clean(c["hint"]),
                        spec="",
                        note="登录窗口的搜索卡片，需核对规格和运费",
                    )
                )
                if len(rows) >= 4:
                    break
            return rows
        url = detail(url)[2]
        p = self._product(site, url)
        if op == "inspect":
            d = p.evaluate(DOM)
            if BLOCK.search(d["head"]):
                raise ValueError("请先在平台完成登录或验证")
            return {
                "title": clean(d["title"]),
                "spec": " ".join(filter(None, map(clean, d["selected"]))),
                "activity": list(filter(None, map(clean, d["offers"]))),
                "amount": page_money(d["prices"]),
            }
        if op == "claim":
            return self._claim(p, url)
        if op == "prepare":
            if not cap or not spec or len(spec) < 2:
                raise ValueError("请明确商品规格和价格上限")
            if claim and self._claim(p, url).get("uncertain"):
                raise ValueError("领券回执不明，已停止后续动作")
            return self._prepare(p, site, url, cap, spec, submit)
        raise ValueError("未知动作")

    def _claim(self, p, url):
        count = 0
        confirmed = 0
        for _ in range(5):
            if detail(p.url)[2] != url or BLOCK.search(
                p.locator("body").inner_text()[:1700]
            ):
                break
            targets = p.locator(
                'button:visible,a:visible,[role="button"]:visible'
            ).filter(
                has_text=re.compile(r"^\s*(免费领取|领取|立即领取|领券|领取优惠券)\s*$")
            )
            hit = False
            for i in range(min(targets.count(), 12)):
                element = targets.nth(i)
                info = element.evaluate(
                    r"""e=>[e.innerText.trim(),e.parentElement.innerText.trim(),e.getAttribute('href')||'']"""
                )
                title, box, href = info
                if href and not href.startswith("#"):
                    continue
                action = ("coupon", url, normalize(box))
                if (
                    not allow_coupon(title, box)
                    or action in self.attempted
                    or not element.is_enabled()
                ):
                    continue
                if detail(p.url)[2] != url:
                    break
                self.attempted.add(action)
                count += 1
                hit = True
                parent = element.evaluate_handle("e => e.parentElement")
                try:
                    element.click(timeout=2600)
                    p.wait_for_function(
                        "e => e.isConnected && /已领取|领取成功|已领券/.test(e.innerText)",
                        arg=parent,
                        timeout=2000,
                    )
                    confirmed += 1
                except Exception:
                    return {
                        "message": f"已核到 {confirmed} 张券，另一次领取状态不明，已停止。",
                        "uncertain": True,
                    }
                finally:
                    parent.dispose()
                break
            if not hit:
                break
        return {
            "message": f"平台已显示 {confirmed} 张领取成功，优惠以结算页为准。"
            if count
            else "没有找到能确认免费且无需附加操作的券，请查看商品活动区。"
        }

    def _prepare(self, p, site, url, cap, spec, submit):
        d = p.evaluate(DOM)
        price = page_money(d["prices"])
        if (
            detail(p.url)[2] != url
            or not price
            or price > cap
            or BLOCK.search(d["head"])
        ):
            raise ValueError("商品、价格上限或登录状态没有核实，请在平台确认")
        if normalize(spec) not in [normalize(x) for x in d["selected"]] + [
            normalize(" ".join(d["selected"]))
        ]:
            raise ValueError("所选规格与要求不一致，请在平台选中后再试")
        if DANGER.search(normalize(p.locator("body").inner_text())):
            raise ValueError("检测到先用后付、免密或其他交易风险，已停在商品页")
        if ("order", url) in self.attempted:
            raise ValueError("已尝试过该商品，请先查订单记录，禁止重复提交")
        button = p.locator('button:visible,a:visible,[role="button"]:visible').filter(
            has_text=re.compile(r"^\s*(去结算|进入结算|确认订单信息)\s*$")
        )
        if button.count() != 1:
            raise ValueError("无法确认唯一结算入口，请在平台继续")
        if detail(p.url)[2] != url:
            raise ValueError("商品页发生变化")
        previous = list(p.context.pages)
        button.click(timeout=3500)
        try:
            p.wait_for_function(
                "u=>location.href!==u||document.body.innerText.includes('提交订单')",
                arg=url,
                timeout=3800,
            )
        except Exception:
            pass
        tabs = [t for t in p.context.pages if t not in previous]
        checkout = tabs[0] if len(tabs) == 1 else p
        checkout.wait_for_load_state("domcontentloaded", timeout=12000)
        checkout.bring_to_front()
        if not submit:
            return {
                "message": "已打开购买流程，请在官方页核对优惠、规格、数量和收货地址。未提交订单。"
            }

        def snapshot():
            state = checkout.evaluate(
                """()=>({url:location.href,text:document.body.innerText,urls:Array.from(document.querySelectorAll('a[href]')).filter(e=>e.getClientRects().length).map(e=>e.href)})"""
            )
            state.update(
                spec=spec,
                goods=sorted(
                    set(x[2] for u in state.pop("urls") if (x := detail(u))[2])
                ),
            )
            return state

        state = snapshot()
        reason = review_order(site, url, cap, state)
        if reason:
            return {"message": reason + "，未提交。请在平台接手。"}
        last = checkout.locator('button:visible,[role="button"]:visible').filter(
            has_text=re.compile(r"^\s*提交订单\s*$")
        )
        if last.count() != 1 or not last.is_enabled() or snapshot() != state:
            return {"message": "确认页发生变化或按钮不唯一，未提交。"}
        self.attempted.add(("order", url))
        last.click(timeout=3500)
        try:
            checkout.get_by_text(
                re.compile("订单提交成功|等待付款|待付款")
            ).first.wait_for(timeout=5300)
            return {
                "message": "平台显示订单已创建，请核实金额并自行付款。工具不会操作收银台。"
            }
        except Exception:
            return {
                "message": "已尝试一次提交，结果未知。请先查订单记录，不要重复下单。"
            }
