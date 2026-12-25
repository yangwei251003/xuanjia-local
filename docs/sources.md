# 调研与接入记录

核对日期为 2026 年 12 月 24 日。以官方说明、可读页面和本地执行回执为依据，第三方仓库仅用于研究设计，未复制程序或商品素材。

## 从搜索到交易

| 来源 | 核对结果与实现 |
| --- | --- |
| [Codex 非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode) · [登录](https://learn.chatgpt.com/docs/auth) · [额度](https://learn.chatgpt.com/docs/pricing) | 通过本机桌面版 CLI 执行，一次性只读会话、结果结构约束和检索来源核对。认证方式不是 ChatGPT 时不运行。 |
| [GPT‑6.3 Astra](https://openai.com/index/introducing-gpt-6-3-astra/) | 固定使用 gpt-6.3-astra，模型不可用时报告原因。 |
| [京东券规则](https://help.jd.com/user/issue/169-1077.html) · [抖音小店优惠券规则](https://school.jinritemai.com/doudian/web/articlev0/113696) | 适用品类、账号和叠加限制有差异。商品券与运费券分别算，缺少资格、时效和叠加证据的优惠只做提示。 |
| [京东用户协议](https://ihelp.jd.com/n/help/tip/getTipsFacade.json?tipId=238) · [淘宝声明](https://terms.alicdn.com/legal-agreement/terms/suit_bu1_taobao/suit_bu1_taobao201811121436_80276.html) · [天猫声明](https://terms.alicdn.com/legal-agreement/terms/suit_bu1_tmall/suit_bu1_tmall201801121425_43176.html) · [拼多多协议](https://www.yangkeduo.com/pdd_user_services_agreement.pdf) | 自动化访问、数据获取或第三方工具可能受限。未测试真实领券、代下单、付款，也不处理验证码。 |
| [京东联盟接口](https://jos.jd.com/jdunion) · [阿里官方产品合作](https://home.alibabagroup.com/en-US/document-1991231293551017984) | 推广商品和合作产品能力不足以证明独立应用获准代消费者交易。 |
| [立创用户协议](https://www.szlcsc.com/help/603.html) · [BOM 配单](https://bom.szlcsc.com/) · [嘉立创开放平台](https://www.jlc.com/portal/q7i64392.html) | 公开工程来自立创开源硬件平台。立创商城为选购与配单入口。元器件接口可优先咨询商品信息、价格、库存、订单查询范围，PCB 下单权限不能推定为元器件的消费者下单权限。 |
| [云汉芯城给模型的公开指引](https://www.ickey.cn/llms.txt) · [用户协议](https://www.ickey.cn/content/agr.html) | 按明确的型号搜索入口读取公开数据，限制访问频率，核实型号、币种、厂牌、库存、起订量和增量。遇限制或无证据时停止，不把批量最低档直接用作单片价格。 |
| [Playwright 登录态说明](https://playwright.dev/python/docs/auth) | 独立持久化浏览器目录需要作为敏感数据保护。 |

## 参考实现

- [AgentMart 的报价解释](https://github.com/tangbut1/AgentMart/blob/440f99bccfbc0db6c530b245153e4cb066ffe03d/agentmart-browser/app/browser/extract.py)和[券的互斥关系](https://github.com/tangbut1/AgentMart/blob/440f99bccfbc0db6c530b245153e4cb066ffe03d/agentmart-browser/app/domain/coupontree.py)体现了公开价格、可用资格、实际抵扣与待确认条件之间的区别。该版本未检出明确开源许可证，独立实现。
- [PriceLens 的跨平台分组](https://github.com/wuliao00/PriceLens/blob/834b6df1bbe94137c79105dd8bbcc0e2454602a7/desktop/src/main/utils/platform-compare.js)强调相关关键词与精确同款的差别。该仓库声明 MIT。此处另外检查商品域名、链接、型号和价证。

## 2026 年 12 月 25 日更新

日常购物依靠 Codex 搜索工具、公开的商品页信息和平台搜索入口，不对接电商平台商家 API。1.2.0 按照[官方签名说明](https://open.jlc.com/develop-guide?doc=signature)和[嘉立创官方接口资料](https://www.jlc.com/portal/q6i65111.html)对接查询。SMT 与商城接口的权限、报价口径各自独立。只允许四个固定的查询路径，密钥和原始响应均不展示。商品搜索、账号登录、买家交易授权各自独立。

示例比较[云汉芯城 CH340C](https://www.ickey.cn/detail/1003001425944420/CH340C.html)与[立创商城 C84681](https://item.szlcsc.com/85852.html)的页面记录。对照品牌、型号、封装、最低购买数量和价格档位后，分别使用当时 2.0419 元和 3.33 元的单件标价。示例中的运费由试算输入决定。实际网络查询不沿用示例价格，查不到时显示待核价。
