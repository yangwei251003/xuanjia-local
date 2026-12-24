"""End-to-end, no actual purchases and no account login."""

import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright

import app

dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
try:
    req = urllib.request.Request(
        url + "api",
        data=b'{"op":"start"}',
        headers={"Content-Type": "application/json"},
    )
    urllib.request.urlopen(req)
    raise AssertionError("missing authentication")
except urllib.error.HTTPError as exc:
    assert exc.code == 403
with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True, channel="msedge")
    page = b.new_page(viewport={"width": 1440, "height": 1020}, device_scale_factor=1)
    page.set_default_timeout(10000)
    errs = []
    page.on("pageerror", lambda ex: errs.append(str(ex)))
    click = lambda s: page.locator(s).first.click()
    fill = lambda s, v: page.locator(s).first.fill(v)

    def snap(n):
        page.locator("#toast").wait_for(state="hidden", timeout=6800)
        page.screenshot(path=str(dest / (n + ".png")), animations="disabled")

    try:
        page.goto(url + "#" + app.token)
        page.wait_for_function(
            "()=>!document.querySelector('#connection').innerText.includes('正在检测')",
            timeout=24000,
        )
        print("Connected:", page.locator("#connection").inner_text())
        snap("home")
        if app.bom.sample():
            assert page.locator("#parts tr").count() == 14
            click("#shipping")
            fill("#fee-lc", "0")
            fill("#fee-ic", "6")
            click("#calcFees")
            assert "6.17" in page.locator(".stats").inner_text()
            fill("#mult", "10")
            page.locator("#mult").press("Tab")
            page.wait_for_function(
                "()=>document.querySelector('.stats').innerText.includes('29.06')"
            )
            click("#sample")
            click('[data-r="2"]')
            assert "2.022" in page.locator("#mb").inner_text()
            snap("row")
            click("#dismiss")
            with page.expect_download() as dl:
                click("#export")
            assert "CH340C" in Path(dl.value.path()).read_text(encoding="utf-8-sig")
            dl.value.save_as(dest / "CH340C-采购核对.csv")
            with page.expect_download() as lc:
                click("#matchlist")
            assert (
                len(Path(lc.value.path()).read_text(encoding="utf-8-sig").splitlines())
                == 7
            )
            lc.value.save_as(dest / "CH340C-立创配单-单板用量.csv")
        click("#paste")
        fill(
            "#pasted",
            "型号,封装,数量,立创编号\nCH340C,SOP-16,1,C84681\nAMS1117-3.3,SOT-223,1,C6186",
        )
        click("#import")
        page.wait_for_function("()=>document.querySelectorAll('#parts tr').length===2")
        click('[data-r="1"]')
        click("#addQ")
        fill("#qp", "3.33")
        fill("#qt", "10:2.78 50:2.37")
        click("#verified")
        click("#saveq")
        page.wait_for_function(
            "()=>document.querySelector('.stats').innerText.includes('3.33')"
        )
        click("#dismiss")
        snap("manual-bom")
        click('[data-tab="shop"]')
        fill("#query", "商品比价示例")
        snap("shop")
        for site, price, name in [
            ("jd", "49.90", "洗衣液 2 kg 家庭装"),
            ("tb", "35.70", "洗衣液 2 kg 补充装"),
        ]:
            click("#manual")
            fill("#mTitle", name)
            fill("#mPrice", price)
            page.select_option("#mSite", site)
            if site == "jd":
                page.select_option("#mKind", "estimate")
                fill("#ship", "0")
                click("#addCoupon")
                click(".coupon input[type=checkbox]")
                fill('.coupon input[placeholder="满多少"]', "40")
                fill('.coupon input[placeholder="减多少"]', "15")
            fill("#mSize", "2")
            page.select_option("#mUnit", "kg")
            click("#fit")
            click("#saveOffer")
        assert "35.70" in page.locator(".pick").inner_text()
        assert "34.90" in page.locator("#results").inner_text()
        click('[data-tab="account"]')
        assert page.locator(".account").count() == len(app.SITES)
        page.set_viewport_size({"width": 390, "height": 845})
        click('[data-tab="bom"]')
        snap("mobile")
        assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth")
        assert not errs, errs
        print(
            "UI PASS: security, quote, shipping, export, paste, tiers, discounts, responsive"
        )
    except Exception:
        snap("error")
        print("Errors", errs)
        raise
    finally:
        b.close()
        server.shutdown()
        server.server_close()
