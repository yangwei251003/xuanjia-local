"""嘉立创元器件只读查询。凭据仅在 Windows 当前用户的 DPAPI 存储和签名过程使用。"""

import base64
import ctypes
import datetime as dt
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import threading
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path

VAULT = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "XuanJia" / "jlc-user.dpapi"
HOST = "open-api.jlc.com"
ROUTES = {
    "smt": "/smtOpenApi/smtComponent/selectComponentInfoByCodes",
    "search": "/lcsc/openapi/product/search/global",
    "price": "/lcsc/openapi/product/get/price/by/code",
    "stock": "/lcsc/openapi/stock/select/all/stock/by/id",
}
_guard = threading.Lock()
_block = ""
_last = ""
_smt_message = ""


class JlcError(ValueError):
    pass


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(raw, decode=False):
    if os.name != "nt":
        raise JlcError("请在 Windows 当前用户账户下绑定")
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.addressof(buffer))
    out = Blob()
    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    func = lib.CryptUnprotectData if decode else lib.CryptProtectData
    func.argtypes = [
        ctypes.POINTER(Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(Blob),
    ]
    func.restype = ctypes.c_int
    try:
        if not func(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
            raise JlcError("Windows 当前用户无法解密或保存凭据")
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.memset(buffer, 0, len(raw))
        if out.data:
            ctypes.memset(out.data, 0, out.size)
            ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


def _validate(d):
    if not isinstance(d, dict) or not all(
        isinstance(d.get(k), str) and re.fullmatch(pattern, d[k])
        for k, pattern in [
            ("appId", r"\d{6,24}"),
            ("accessKey", r"[a-zA-Z0-9]{32}"),
            ("secretKey", r"[a-zA-Z0-9]{32}"),
        ]
    ):
        raise JlcError("请核对应用 ID 和两项密钥的格式")
    return {key: d[key] for key in ("appId", "accessKey", "secretKey")}


def save(d):
    global _block, _last, _smt_message
    validated = _validate(d)
    content = _dpapi(json.dumps(validated).encode())
    if json.loads(_dpapi(content, True)) != validated:
        raise JlcError("本机加密回读校验失败")
    with _guard:
        VAULT.parent.mkdir(exist_ok=True, parents=True)
        tmp = VAULT.with_suffix("." + secrets.token_hex(6) + ".tmp")
        try:
            tmp.write_bytes(content)
            os.replace(tmp, VAULT)
        finally:
            tmp.unlink(missing_ok=True)
        _block = _last = _smt_message = ""
        _remember()
    return status()


def _load():
    if not VAULT.is_file():
        raise JlcError("未绑定嘉立创")
    try:
        return _validate(json.loads(_dpapi(VAULT.read_bytes(), True)))
    except Exception:
        raise JlcError("无法读取嘉立创凭据，请在当前 Windows 账户重新绑定") from None


def _remember():
    # 权限失败跨启动暂停。只记本地生成的状态文案，不保留网关响应或凭据字段。
    try:
        vault_stamp = VAULT.stat().st_mtime_ns
        VAULT.with_suffix(".status").write_bytes(
            _dpapi(json.dumps([vault_stamp, _block, _last, _smt_message]).encode())
        )
    except (OSError, JlcError):
        pass


def restore():
    global _block, _last, _smt_message
    if not VAULT.exists():
        return
    try:
        stamp, block, last, *other = json.loads(
            _dpapi(VAULT.with_suffix(".status").read_bytes(), True)
        )
        if stamp == VAULT.stat().st_mtime_ns:
            _block, _last = block, last
            _smt_message = other[0] if other else ""
    except (OSError, ValueError, TypeError):
        pass


def status():
    return {
        "bound": VAULT.is_file(),
        "message": _last or ("已加密保存，待验证" if VAULT.is_file() else "未绑定"),
        "blocked": bool(_block),
        "smt": _smt_message,
    }


def enabled():
    return VAULT.is_file() and not _block


def _header(path, body, keys, nonce, stamp):
    prefix = f"POST\n{path}\n{stamp}\n{nonce}\n".encode()
    signed = hmac.new(
        keys["secretKey"].encode(), prefix + body + b"\n", hashlib.sha256
    ).digest()
    sig = base64.b64encode(signed).decode()
    return f'JOP appid="{keys["appId"]}",accesskey="{keys["accessKey"]}",timestamp="{stamp}",nonce="{nonce}",signature="{sig}"'


def _post(route, payload):
    path = ROUTES[route]
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Accept": "application/json",
        "Authorization": _header(
            path, body, _load(), secrets.token_hex(16), int(time.time())
        ),
    }
    conn = http.client.HTTPSConnection(HOST, timeout=10)
    try:
        conn.request("POST", path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read(2000001)
        try:
            result = json.loads(raw, parse_float=Decimal) if len(raw) <= 2000000 else {}
        except Exception:
            result = {}
        return resp.status, result if isinstance(result, dict) else {}
    except Exception:
        raise JlcError("嘉立创网络连接失败，请检查网络") from None
    finally:
        conn.close()


def request(route, value, check=False):
    global _block, _last
    if route == "search":
        if not isinstance(value, str) or not re.fullmatch(
            r"[A-Za-z0-9#+()_./-]{2,60}", value
        ):
            raise JlcError("请填写立创编号或元件型号")
        payload = {"keyword": value}
    elif (
        route in ("stock", "price")
        and isinstance(value, list)
        and 0 < len(value) <= 50
        and all(re.fullmatch(r"C[0-9]{2,12}", x) for x in value)
    ):
        payload = {"productCodeList": value}
    else:
        raise JlcError("仅允许查询商品、库存或阶梯价")
    with _guard:
        if _block and not check:
            raise JlcError(_block)
        try:
            http, data = _post(route, payload)
            code = str(data.get("code", ""))
            if (
                http != 200
                or code not in {"0", "200"}
                or data.get("successful") is False
                or not isinstance(data.get("data"), list)
            ):
                message = str(data.get("message", ""))
                if (
                    http == 401
                    or code == "401"
                    or re.search("签名|验签|密钥|认证", message)
                ):
                    reason = "签名未通过，请检查密钥、应用 ID 和电脑时间"
                elif (
                    http == 429 or code == "429" or re.search("额度|限流|配额", message)
                ):
                    reason = "查询额度不足或已限流，请在开放平台检查接口额度"
                elif re.search("白名单|IP地址|IP不", message, re.I):
                    reason = "请检查嘉立创应用的 IP 白名单"
                elif (
                    http == 403
                    or code == "403"
                    or re.search("开通|权限|授权|业务线", message)
                ):
                    reason = "请检查应用是否获准使用元器件与 MRO 查询"
                else:
                    reason = "暂未获得有效的商品响应"
                _block = (
                    f"{reason}（HTTP {http}"
                    + (f" · {code}" if re.fullmatch(r"-?[0-9]{1,8}", code) else "")
                    + "）"
                )
                raise JlcError(_block)
            _block = ""
            rows = [x for x in data["data"] if isinstance(x, dict)]
            _last = (
                "已连接，接口未返回商品数据" if not rows else "已连接 · 商品查询成功"
            )
            return rows
        except JlcError as exc:
            _last = str(exc)
            raise
        finally:
            _remember()


def verify():
    global _last
    matched = []
    for route, body in (
        ("search", "C84681"),
        ("price", ["C84681"]),
        ("stock", ["C84681"]),
    ):
        rows = request(route, body, check=True)
        if any(str(x.get("productCode", "")).upper() == "C84681" for x in rows):
            matched.append(route)
    _last = (
        "商城查询已验证 · 商品、价格和库存"
        if len(matched) == 3
        else f"接口已连接，{len(matched)}/3 项返回测试商品"
    )
    _remember()
    return dict(status(), matched=len(matched) == 3)


def _price_steps(item):
    steps = {}
    for p in item.get("priceList") or []:
        try:
            n = int(p.get("startStep", 0))
            price = Decimal(str(p.get("discountedPrice") or p.get("originPrice") or 0))
            if not price.is_finite() or not (0 < price < 1000000 and 0 < n <= 9999999):
                continue
            value = format(price, "f")
            if re.fullmatch(r"\d{1,6}(?:\.\d{1,8})?", value):
                steps[n] = value
        except (ValueError, TypeError, InvalidOperation, AttributeError):
            continue
    return [[n, steps[n]] for n in sorted(steps)]


def _avail(item):
    data = {str(k).lower(): v for k, v in item.items()}
    values = [
        data.get(k)
        for k in ("szvalidnumber", "jsvalidnumber", "gdstocknum", "jsstocknum")
    ]
    nums = [max(0, x) for x in values if type(x) is int]
    return sum(nums) if nums else None


def _quote(row, item, stock):
    code = str(item.get("productCode", "")).upper()
    if not re.fullmatch(r"C\d{2,12}", code) or (row.get("code") or "").upper() != code:
        return
    tiers = _price_steps(item)
    if not tiers:
        return
    pid = str(item.get("productId", ""))
    if not re.fullmatch(r"[1-9]\d{1,11}", pid):
        return
    available = _avail(stock)
    minimum = tiers[0][0]
    if available is None or available < minimum:
        return
    return dict(
        row=row["id"],
        site="lc",
        url=f"https://item.szlcsc.com/{pid}.html",
        min=minimum,
        step=1,
        price=tiers[0][1],
        stock=available,
        tiers=tiers,
        automatic=True,
        disabled=bool(row.get("flags")),
        remark=f"嘉立创 API · {code} · 库存 {available} · {dt.datetime.now():%m-%d %H:%M} · 按首档估算，包装倍数以商城为准",
    )


def batch(rows, cancel, update):
    if not enabled():
        return []
    ids = list(
        dict.fromkeys(
            r["code"].upper()
            for r in rows
            if re.fullmatch(r"C\d{2,12}", r.get("code", ""), re.I)
        )
    )
    results = []
    for start in range(0, len(ids), 50):
        if cancel.is_set():
            break
        page = ids[start : start + 50]
        update(f"嘉立创 · 正在核对 {len(page)} 个物料的价格和库存")
        try:
            prices = request("price", page)
            if not prices or cancel.is_set():
                break
            stocks = {
                str(x.get("productCode", "")).upper(): x for x in request("stock", page)
            }
        except JlcError:
            break
        by_code = {str(x.get("productCode", "")).upper(): x for x in prices}
        for r in rows:
            code = r.get("code", "").upper()
            if code not in page or code not in by_code or code not in stocks:
                continue
            if q := _quote(r, by_code[code], stocks[code]):
                results.append(q)
    return results


def single(query, component=None):
    """仅对明确的立创编号或含厂牌和封装的元件查询调用。"""
    if not enabled():
        return None
    by_code = re.fullmatch(
        r"(?:立创(?:商城)?\s*)?(C\d{3,12})(?:\s+([1-9]\d{0,5})\s*[件片个])?",
        query,
        re.I,
    )
    if not by_code and not component:
        return None
    term = by_code[1].upper() if by_code else component["mpn"].upper()
    qty = int(by_code[2] or 1) if by_code else component["qty"]
    candidates = []
    try:
        items = request("search", term)
    except JlcError:
        return None
    for item in items:
        code = str(item.get("productCode", "")).upper()
        model = str(item.get("productModel", "")).upper()
        pkg = str(item.get("standard", "")).upper()
        brand = str(item.get("brandName", "")).upper()
        if by_code:
            if code != term:
                continue
        elif (
            model != term
            or pkg != component["pkg"].upper()
            or component["brand"] not in re.split(r"[\s/()（）]+", brand)
        ):
            continue
        q = _quote(dict(id=1, code=code), item, item)
        if not q or not q["min"] <= qty <= q["stock"]:
            continue
        price = next(v for k, v in reversed(q["tiers"]) if k <= qty)
        total = int(
            (Decimal(price) * 100 * qty).quantize(
                Decimal("1"), rounding="ROUND_HALF_UP"
            )
        )
        if not 0 < total <= 100000000:
            continue
        candidates.append(
            dict(
                site="lc",
                title=(brand + " " + model)[:75],
                spec=f"{code} · {pkg[:40]} · {qty} 件",
                url=q["url"],
                source=q["url"],
                priceSource=q["url"],
                kind="page",
                amount=total,
                unitPrice=price,
                unit="piece",
                size=qty,
                proof=q["remark"],
                fit="符合",
                day=dt.date.today().isoformat(),
                note="嘉立创官方接口报价，优惠及运费以结算页为准。",
            )
        )
    return min(candidates, key=lambda x: x["amount"], default=None)


def smt(code):
    """查询公共贴片库，不读取客户私有库存，不将贴片价作为商城价格。"""
    global _smt_message
    if not isinstance(code, str) or not re.fullmatch(r"C\d{2,12}", code):
        raise JlcError("请填写 C 开头的立创商品编号")
    with _guard:
        try:
            http, d = _post("smt", {"componentCodeList": [code]})
            if (
                http != 200
                or str(d.get("code")) not in ("200", "0")
                or d.get("successful") is False
                or not isinstance(d.get("data"), list)
            ):
                raise JlcError(f"SMT 资料查询未通过（HTTP {http}），请检查权限和额度")
            row = next(
                (
                    v
                    for v in d["data"]
                    if isinstance(v, dict)
                    and str(v.get("componentCode", "")).upper() == code
                ),
                None,
            )
            if not row:
                raise JlcError("SMT 连接成功，未返回这个编号")
            prices = []
            for step in (row.get("smtComponentPriceInfoVOList") or [])[:24]:
                if (
                    not isinstance(step, dict)
                    or str(step.get("componentCode", code)).upper() != code
                ):
                    continue
                cost = str(step.get("productPrice", ""))
                n = step.get("startNumber")
                end = step.get("endNumber")
                if (
                    re.fullmatch(r"\d{1,6}(?:\.\d{1,9})?", cost)
                    and Decimal(cost) > 0
                    and type(n) is int
                    and n > 0
                    and type(end) is int
                    and (end == -1 or end >= n)
                ):
                    prices.append(
                        dict(
                            start=n,
                            end=end,
                            unit=format(Decimal(cost).normalize(), "f"),
                        )
                    )
            _smt_message = f"已验证 · {dt.datetime.now():%m-%d %H:%M}"
            return dict(
                code=code,
                brand=str(row.get("componentBrand") or "")[:50],
                mpn=str(row.get("componentModel") or "")[:64],
                pkg=str(row.get("componentSpecification") or "")[:70],
                stock=row.get("stockNum") if type(row.get("stockNum")) is int else None,
                tiers=prices,
            )
        except JlcError as ex:
            _smt_message = str(ex)
            raise
        finally:
            _remember()
