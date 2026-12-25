import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import astra
import bom
import catalog
import shop
import stock


class Core(unittest.TestCase):
    def test_chip(self):
        text = "厂牌：\nWCH/南京沁恒微电子\n封装：\nSOP-16\n描述：\nUSB\n库存：\n301\n起订量：\n1\n增量：\n1\n1+\n￥2.123\n5000+\n￥1.6543"
        data = dict(
            text=text,
            model="CH340C",
            url="https://www.ickey.cn/detail/12345678/CH340C.html",
        )
        row = dict(id=1, mpn="CH340C", pkg="SOP-16_L10.0", brand="WCH(南京沁恒)")
        q = stock.card(row, "CH340C", data)
        self.assertFalse(q["disabled"])
        self.assertEqual(q["tiers"], [[1, "2.123"], [5000, "1.6543"]])
        self.assertTrue(stock.card(dict(row, pkg="SOP-8"), "CH340C", data)["disabled"])
        self.assertTrue(
            stock.card(dict(row, brand="Other"), "CH340C", data)["disabled"]
        )
        self.assertIsNone(stock.card(row, "CH340N", data))
        self.assertIsNone(
            stock.card(row, "CH340C", dict(data, text=text.replace("￥", "$")))
        )

    def test_retail_components(self):
        self.assertIsNone(stock.component_request("CH340C 模块"))
        self.assertIsNone(stock.component_request("CH340C SOP-16"))
        row = stock.component_request("沁恒 CH340C SOP-16 10 件")
        self.assertEqual(row["qty"], 10)
        q = dict(
            row=1,
            site="ic",
            url="https://www.ickey.cn/detail/12345678/CH340C.html",
            disabled=False,
            min=1,
            step=1,
            stock=301,
            tiers=[[1, "2.0419"], [10, "1.9865"], [5000, "1.9585"]],
            remark="测试",
        )
        self.assertEqual(stock.retail_offer(row, [q])["amount"], 1987)
        for bad in (dict(disabled=True), dict(stock=9), dict(min=20), dict(step=50)):
            self.assertIsNone(stock.retail_offer(row, [dict(q, **bad)]))

    def test_urls(self):
        for bad in [
            "http://item.jd.com/123456.html",
            "https://item.jd.com.bad.com/123456.html",
            "https://www.jd.com/pay",
            "https://item.taobao.com/item.htm?id=12345&id=12567",
            "https://user@item.jd.com/912345.html",
            "https://item.jd.com/123456.html?token=foo",
            "https://localhost/pay",
            "javascript:alert(1)",
        ]:
            self.assertFalse(catalog.detail(bad)[0])
        self.assertEqual(
            catalog.detail(
                "https://item.taobao.com/item.htm?id=123456&spm=adv&skuId=98765"
            )[2],
            "https://item.taobao.com/item.htm?id=123456&skuId=98765",
        )
        self.assertEqual(
            catalog.detail("https://item.jd.com/product/pWrkPb75a1pc2I1p5op2pw.html")[
                0
            ],
            "jd",
        )
        self.assertEqual(
            catalog.detail("https://item.szlcsc.com/85852.html?from=kw")[0], "lc"
        )
        self.assertRaises(ValueError, bom.project_url, "https://evil.com/cool_t/ch")

    def test_money(self):
        self.assertEqual(catalog.money("12.10"), 1210)
        for v in ("0", "1e3", "-2", False, "22.456"):
            self.assertIsNone(catalog.money(v))
        for x in (
            "满299减20元",
            "立减20元",
            "定金20元",
            "销量20",
            "价格20元起",
            "赠20元券",
            "规格20g",
            "每期20元",
        ):
            self.assertFalse(catalog.contains_price(x, 2000), x)
        self.assertTrue(catalog.contains_price("本品到手价￥20.90", 2090))

    def test_receipts(self):
        url = "https://item.jd.com/123456.html"
        row = {
            "title": "M185",
            "url": url,
            "price": "32.50",
            "proof": "京东到手价32.50元",
            "platform": "京东",
            "fit": "符合",
        }
        sample = {"items": [row], "preferred_url": url}
        stub = [dict(title="M185鼠标", url=url, snippet=row["proof"])]
        self.assertFalse(astra.extract(sample, [], ["jd"])["items"])
        result = astra.extract(sample, stub, ["jd"])["items"][0]
        self.assertTrue(result["preferred"])
        self.assertEqual(result["amount"], 3250)
        row["price"] = "22.50"
        self.assertIsNone(astra.extract(sample, stub, ["jd"])["items"][0]["amount"])

    def test_import(self):
        ts = '规格,位号,数量,封装,制造商料号,立创编号\n1k,"R1,R2",2,0603,A,C9999\n5.1k,R2,1,0402,,'
        r = bom.parse(ts.encode("gb18030"))
        self.assertEqual(r[0]["qty"], 2)
        self.assertIn("重复位号", r[1]["flags"])
        r = bom.parse(
            "Name\tDesignator\tPackage\tManufacturer Part\n10k\tR1,R2\t0603\tA"
        )
        self.assertEqual(r[0]["qty"], 2)
        self.assertRaises(ValueError, bom.parse, "Nonsense")

    def test_excel(self):
        import openpyxl

        wb = openpyxl.Workbook()
        wb.active.append(["数量", "型号", "封装", "商品编号"])
        wb.active.append([3, "CH340C", "SOP-16", "C84681"])
        mock = io.BytesIO()
        wb.save(mock)
        self.assertEqual(bom.parse(mock.getvalue())[0]["code"], "C84681")

    def test_coupon(self):
        self.assertTrue(shop.allow_coupon("免费领取", "满100减10 店铺券 免费领取"))
        for s in (
            "开通会员免费领取优惠券",
            "优惠券免费领取 需关注",
            "领取",
            "免费领取订阅优惠券",
            "优惠券积分兑换免费领取",
        ):
            self.assertFalse(shop.allow_coupon("领取", s))

    def test_order(self):
        u = "https://item.jd.com/123456.html"
        state = dict(
            url="https://trade.jd.com/shopping/order/getOrderInfo.action",
            text="蓝色A款 共1件商品 应付总额：￥90.00 提交订单后请手动支付",
            spec="蓝色A款",
            goods=[u],
        )
        self.assertFalse(shop.review_order("jd", u, 9000, state))
        self.assertTrue(shop.review_order("jd", u, 8999, state))
        for t in (
            "先用后付",
            "免密",
            "分期付款",
            "共2件",
            "应付总额：￥99.99",
            "货到付款",
            "立即支付",
            "订金支付 免确认",
        ):
            self.assertTrue(
                shop.review_order("jd", u, 9000, dict(state, text=state["text"] + t))
            )
        for fields in [
            dict(url="https://pay.jd.com/"),
            dict(goods=[]),
            dict(goods=[u, u]),
            dict(spec="其他"),
            dict(text="共1件 应付金额￥12"),
        ]:
            self.assertTrue(shop.review_order("jd", u, 9000, dict(state, **fields)))


if __name__ == "__main__":
    unittest.main()
