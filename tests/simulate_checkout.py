"""离线模拟页。路由拦截全部请求，既不使用账号也不连接真实交易系统。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright

from shop import Browser

u = "https://item.jd.com/123456.html"
checkout = "https://trade.jd.com/fixture"
product = (
    """<meta charset="utf-8"><h1>测试元件</h1><div class="main-price">￥8.00</div>
<div class="sku"><span class="selected">蓝色A款</span></div>
<div>商品券 满8减1 <button onclick="this.innerText='已领取'">免费领取</button></div>
<div>开通会员优惠券<button onclick="window.fee=true">免费领取</button></div>
<button onclick="location.href='"""
    + checkout
    + """'">进入结算</button>"""
)


def test():
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="msedge", headless=True)
        ctx = b.new_context(service_workers="block")

        def route(r):
            body = "Forbidden"
            if r.request.url == u:
                body = product
            if r.request.url == checkout:
                body = f"""<meta charset="utf-8"><a href="{u}">蓝色A款</a> 共1件商品
            <div>应付总额：￥7.00</div><div>提交订单后请手动支付</div>{risk}
            <button onclick="this.innerText='等待付款';window.submits=(window.submits||0)+1">提交订单</button>
            <button onclick="window.paid=true">去付款</button>"""
            r.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)

        ctx.route("**/*", route)
        for risk, submit, expected in [
            ("", False, 0),
            ("先用后付", True, 0),
            ("", True, 1),
        ]:
            p = ctx.new_page()
            p.goto(u)
            helper = object.__new__(Browser)
            helper.attempted = set()
            assert "1 张" in helper._claim(p, u)["message"]
            assert not p.evaluate("!!window.fee")
            try:
                helper._prepare(p, "jd", u, 800, "蓝色A款", submit)
            except ValueError as ex:
                assert "风险" in str(ex)
            else:
                raise AssertionError("membership risk not blocked")
            p.evaluate(
                "document.querySelector('button[onclick*=fee]').parentElement.remove()"
            )
            v = helper._prepare(p, "jd", u, 800, "蓝色A款", submit)
            assert p.evaluate("window.submits||0") == expected, v
            assert not p.evaluate("!!window.paid")
            if expected:
                p.goto(u)
                p.evaluate(
                    "document.querySelector('button[onclick*=fee]').parentElement.remove()"
                )
                try:
                    helper._prepare(p, "jd", u, 800, "蓝色A款", True)
                except ValueError as ex:
                    assert "已尝试" in str(ex)
                else:
                    raise AssertionError("duplicate attempt")
            p.close()
        b.close()


if __name__ == "__main__":
    test()
    print(
        "PASS simulated only: free coupon, excluded paid membership, checkout stop, deferred-payment block, single unpaid order, duplicate block, no payment"
    )
