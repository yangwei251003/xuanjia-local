"""离线测试。使用临时保险库和模拟响应，不读取用户的真实绑定。"""

import base64
import hashlib
import hmac
import os
import sys
import tempfile
import threading
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import jlc


class TestJlc(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for key, value in {
            "VAULT": Path(tmp.name) / "mock.dpapi",
            "_last": "",
            "_smt_message": "",
            "_block": "",
        }.items():
            p = patch.object(jlc, key, value)
            p.start()
            self.addCleanup(p.stop)
        self.d = dict(appId="1" * 18, accessKey="a" * 32, secretKey="S" * 32)

    def test_sign(self):
        body = '{"keyword":"C84681"}'.encode()
        n = "n" * 32
        stamp = 1700000000
        path = jlc.ROUTES["search"]
        expected = hmac.new(
            b"S" * 32,
            b"\n".join(
                [b"POST", path.encode(), str(stamp).encode(), n.encode(), body, b""]
            ),
            hashlib.sha256,
        ).digest()
        h = jlc._header(path, body, self.d, n, stamp)
        self.assertIn(base64.b64encode(expected).decode(), h)
        self.assertNotIn(self.d["secretKey"], h)
        self.assertEqual(set(jlc.ROUTES), {"search", "price", "stock", "smt"})

    def test_dpapi_roundtrip(self):
        if os.name != "nt":
            self.skipTest("DPAPI 仅 Windows 可用")
        state = jlc.save(self.d)
        self.assertTrue(state["bound"])
        self.assertEqual(self.d, jlc._load())
        for v in self.d.values():
            self.assertNotIn(v, str(state))
            self.assertNotIn(v.encode(), jlc.VAULT.read_bytes())
        with self.assertRaises(jlc.JlcError):
            jlc.save({**self.d, "appId": "invalid"})
        self.assertEqual(self.d, jlc._load())

    def test_separate_permissions(self):
        jlc.VAULT.touch()
        good = {
            "code": 200,
            "data": [
                dict(
                    componentCode="C84681",
                    componentModel="CH340C",
                    smtComponentPriceInfoVOList=[
                        dict(startNumber=1, endNumber=9, productPrice="3.330")
                    ],
                )
            ],
        }
        with patch.object(
            jlc,
            "_post",
            side_effect=[(403, {"code": 403, "message": "接口权限不足"}), (200, good)],
        ) as post:
            with self.assertRaises(jlc.JlcError):
                jlc.verify()
            self.assertFalse(jlc.enabled())
            with self.assertRaises(jlc.JlcError):
                jlc.request("search", "C84681")
            self.assertEqual(jlc.smt("C84681")["tiers"][0]["unit"], "3.33")
            self.assertEqual(post.call_count, 2)
            self.assertFalse(jlc.enabled())
        with patch.object(jlc, "_post", return_value=(200, {"code": 200, "data": []})):
            self.assertFalse(jlc.verify()["matched"])
        with patch.object(jlc, "_post") as post:
            with self.assertRaises(jlc.JlcError):
                jlc.request("order", {})
            with self.assertRaises(jlc.JlcError):
                jlc.smt("bad")
            self.assertIsNone(jlc.single("润唇膏"))
            post.assert_not_called()

    def test_matched_only(self):
        jlc.VAULT.touch()
        item = dict(
            productId=85852,
            productCode="C84681",
            priceList=[
                dict(startStep=1, originPrice="3.33"),
                dict(startStep=10, discountedPrice="2.78"),
            ],
        )
        stock = dict(productCode="C84681", szValidNumber=15, jsValidNumber=2)
        with patch.object(jlc, "request", side_effect=[[item], [stock]]):
            r = jlc.batch(
                [dict(id=2, code="C84681"), dict(id=1, code="C12345")],
                threading.Event(),
                lambda msg: None,
            )
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["stock"], 17)
        self.assertEqual(r[0]["row"], 2)
        self.assertEqual(r[0]["tiers"][1], [10, "2.78"])
        with patch.object(jlc, "request", return_value=[dict(item, gdStockNum=20)]):
            self.assertEqual(jlc.single("C84681 10 件")["amount"], 2780)
            self.assertIsNone(jlc.single("C84681 50 件"))
