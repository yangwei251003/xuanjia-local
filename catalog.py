"""平台入口、外链限制和跨来源商品标识。"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import parse_qs, quote_plus, urlencode, urlsplit, urlunsplit

SITES = {
    "lc": (
        "立创商城",
        "www.szlcsc.com",
        "so.szlcsc.com/global.html?k={q}",
        "cart.szlcsc.com/",
    ),
    "ic": ("云汉芯城", "www.ickey.cn", "search.ickey.cn/?keyword={q}", None),
    "jd": (
        "京东",
        "www.jd.com",
        "search.jd.com/Search?keyword={q}&enc=utf-8",
        "cart.jd.com/cart_index",
    ),
    "tb": (
        "淘宝",
        "www.taobao.com",
        "s.taobao.com/search?q={q}",
        "cart.taobao.com/cart.htm",
    ),
    "tm": (
        "天猫",
        "www.tmall.com",
        "list.tmall.com/search_product.htm?q={q}",
        "cart.taobao.com/cart.htm",
    ),
    "pdd": (
        "拼多多",
        "mobile.yangkeduo.com",
        "mobile.yangkeduo.com/search_result.html?search_key={q}",
        None,
    ),
    "dy": ("抖音商城", "www.douyin.com", "www.douyin.com/search/{q}?type=goods", None),
    "sn": (
        "苏宁易购",
        "www.suning.com",
        "search.suning.com/{q}/",
        "cart.suning.com/cart.do",
    ),
    "vip": ("唯品会", "www.vip.com", "category.vip.com/suggest.php?keyword={q}", None),
}
PLATFORMS = {v[0]: k for k, v in SITES.items()}
# 只把明确匹配的商品详情页作为交易入口。其他网页只能作为出处。
DETAILS = [
    ("lc", "item.szlcsc.com", r"/(\d+)\.html", ""),
    ("ic", "www.ickey.cn", r"/detail/(\d+/[A-Za-z0-9%_+().~-]+)\.html", ""),
    ("jd", "item.jd.com", r"/(?:product/)?([\w-]{5,80})\.html", ""),
    ("jd", "item.m.jd.com", r"/product/([\w-]{5,80})\.html", ""),
    ("tb", "item.taobao.com", r"/item\.htm", "id"),
    ("tm", "detail.tmall.com", r"/item\.htm", "id"),
    ("tm", "detail.tmall.hk", r"/(?:hk/)?item\.htm", "id"),
    ("pdd", "mobile.yangkeduo.com", r"/goods\d*\.html", "goods_id"),
    ("pdd", "mobile.pinduoduo.com", r"/goods\d*\.html", "goods_id"),
    ("dy", "haohuo.jinritemai.com", r"/views/product/item\d*\.html", "id"),
    ("dy", "haohuo.jinritemai.com", r"/ecommerce/trade/detail/index\.html", "id"),
    ("dy", "www.douyin.com", r"/(?:mall/)?product/(\d+)", ""),
    ("sn", "product.suning.com", r"/(\d+/\d+)\.html", ""),
    ("sn", "m.suning.com", r"/product/(\d+/\d+)\.html", ""),
    ("vip", "www.vip.com", r"/detail-(\d+-\d+)\.html", ""),
    ("vip", "detail.vip.com", r"/detail-(\d+-\d+)\.html", ""),
]


def short(raw, limit=100):
    return re.sub(
        r"[\s\x00-\x1f\u202a-\u202e\u2066-\u2069]+", " ", str(raw or "")
    ).strip()[:limit]


def link(raw):
    if (
        not isinstance(raw, str)
        or len(raw) > 1500
        or re.search(r'[\x00-\x20\\<>"@]', raw)
    ):
        return ""
    try:
        u = urlsplit(raw)
        if u.scheme != "https" or not re.fullmatch(
            r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,20}", u.netloc.lower()
        ):
            return ""
        if u.netloc.lower().endswith(
            (
                ".local",
                ".internal",
                ".test",
                ".localhost",
                ".lan",
                ".home",
                ".localdomain",
            )
        ):
            return ""
        if re.search(
            r"(?:session|cookie|ticket|token|pwd|password|secret|authorization|ssid|redirect|returnurl)=",
            u.query,
            re.I,
        ):
            return ""
        keep = [
            s
            for s in u.query.split("&")
            if not re.match(
                r"(?:utm_\w+|lcsc_vid|jlc_vid|jspm|spm|fromZone|clickid|gclid|fbclid|_gl)=",
                s,
                re.I,
            )
        ]
        return urlunsplit(("https", u.netloc.lower(), u.path, "&".join(keep), ""))
    except ValueError:
        return ""


def detail(raw):
    u = urlsplit(link(raw))
    for site, host, rule, field in DETAILS:
        if host != u.hostname:
            continue
        hit = re.fullmatch(rule, u.path, flags=re.ASCII)
        if not hit:
            continue
        args = parse_qs(u.query)
        if field:
            if len(args.get(field, [])) != 1 or not re.fullmatch(
                "[0-9]{4,30}", args[field][0]
            ):
                continue
            key = args[field][0]
            params = {field: key}
            if site in {"tm", "tb"} and re.fullmatch(
                r"[0-9]{4,30}", args.get("skuId", [""])[0]
            ):
                params["skuId"] = args["skuId"][0]
        else:
            key = hit[1]
            params = {}
        return site, key, urlunsplit(("https", host, u.path, urlencode(params), ""))
    return "", "", ""


def entry(site, action, query=""):
    title, home, search, cart = SITES[site]
    if action == "cart" and cart:
        return "https://" + cart
    if action == "search" and query.strip():
        q = quote_plus(query.strip()[:96]).replace("+", "%20")
        if q in (".", ".."):
            raise ValueError("请换一个搜索词")
        return "https://" + search.format(q=q)
    return "https://" + home + "/"


def money(raw, *, allow_zero=False):
    if raw is None or isinstance(raw, bool):
        return None
    t = str(raw).strip()
    if not re.fullmatch(r"\d{1,7}(?:\.\d{1,2})?", t):
        return None
    try:
        cents = int((Decimal(t) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        return None
    return cents if (0 if allow_zero else 1) <= cents <= 100000000 else None


def contains_price(text, cents):
    # 规格数字、券面额、销量、分期数和区间均不足以证实成交价。
    if not cents:
        return False
    t = str(text).replace(",", "").replace("，", " ")
    if re.search(r"定金|每期|月供|以旧换新|二手|低至.{0,3}起|订金", t):
        return False
    for m in re.finditer(
        r"(?:[¥￥]|(?:到手价|售价|价格|报价|券后|实付|促销价|现价|单价|价为|到手)[为约：:\s]*|(?<![\d.])(?=\d+(?:\.\d{1,2})?\s*元))\s*(\d{1,7}(?:\.\d{1,2})?)(?![\d.])",
        t,
    ):
        if (
            money(m[1]) == cents
            and not re.search(
                r"满|立减|补贴|优惠券|减|抵扣|省|返|直降",
                t[max(0, m.start() - 4) : m.start()],
            )
            and not re.match(
                r"\s*(?:元)?(?:起|券|补贴|至|[~～-]|/月|优惠券)", t[m.end() :]
            )
        ):
            return True
    return False
