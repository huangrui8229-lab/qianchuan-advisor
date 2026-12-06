# 千川后台取数指南

本地工作台的「标准投放日报」按所选商品和两个北京时间自然日读取。用报表标注的计划与商品归属，未标注的计划只计入合计。支付单数取归因支付订单数，未声明回补截止日时向商家核实成熟度。

账户内的实际状态取自已授权的查询结果，或店主提供的带时间记录。需要核实产品规则时查[千川来源与待核对表](sources.md)。

商家问“要给你看哪张表”，先看**产品名、推商品还是推直播间、日期**，再按下表找对应对象。以下路径来自公开手册与课程，具体入口以店主当前账户可见的页签为准。[千川 PC 工作台](https://qianchuan.jinritemai.com/home)

## 找计划、商品或单场直播

店主说“极速版”“专业版”或“随心推”时，沿用他的叫法，先看当前页面写的是推商品还是推直播间、哪种投放产品。直播全域手册在推直播间的说明里把原专业版和极速版列入 PC 标准投放。仅有版本名时，还不能确定某次投放的成交范围。若店主问“有观看怎么没卖货”，先看建计划时选的目标，再看同一范围的支付单数。[直播全域投放产品手册](https://school.jinritemai.com/doudian/web/articlev0/aJpvpMFYyQzM)

| 商家的问题 | 后台从哪里查 | 带回什么 |
|---|---|---|
| “礼盒有人点，怎么没几个人买？后台还提示商品信息要优化。” | 打开该商品的诊断详情，看点名的是主图、标题、规格还是详情页。例如主图展示了礼盒，默认选中的却是体验装，就对照当时的页面、所选规格和券后价。 | 取同一商品的具体提示及发生时段，再与商品点击和支付变化对齐。仅有一个分数时，原因仍待核查。活动报名资格另查当期活动规则。[抖店商品诊断说明](https://school.jinritemai.com/doudian/web/articlev0/aHe94NdMuN3V) |
| 标准投放：“我想看这条直播计划的订单。” | 在千川计划管理列表定位原计划和日期。若商家提供的是标准投放直播大屏，保留页面上指标的完整列名，尤其是“投放”字样。 | 计划 ID、日期和该计划对应的成交列。截图只有整场总数时，请商家补目标计划那一行及表头。[百应接入千川说明，第 4 问](https://school.jinritemai.com/doudian/web/articlev0/aJpS9WmAc2Yq) · [千川大屏与计划列表说明](https://school.jinritemai.com/doudian/web/articlev0/aJq1dJMYa7R3) |
| 直播全域：“昨晚进房更多，成交却少了，去哪看？” | 在 **数据 → 全域投放数据 → 投后复盘** 定位抖音号、场次和投放时段。要核对当时在卖什么，再到 **抖音电商罗盘 → 直播 → 直播列表** 找同场的趋势与商品明细。 | 同场的时段、主推商品、可见的观看、商品点击和支付列。场中换品或切换投放方式时标出时间，保留各列的单位。[直播全域投后复盘](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8fcn) · [罗盘经营版 · 直播列表](https://school.jinritemai.com/doudian/web/articlev0/aHrV1Z179ify) |
| 商品全域：“是哪款货、哪条视频在花钱？” | 在 **数据 → 全域投放数据** 选择推商品场景，按商品或素材找明细。已知计划时从计划管理进入该计划，查看分商品或分创意数据。 | 商品或素材标识、计划、抖音号、日期及目标行。“其他创意”可能汇集商品卡、图集或未能单列归因的素材，只有合计时保留原行。[商品全域投后观测](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8APt) · [商品全域常见问题](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8L8r) |

## 查零消耗、素材和追投

| 商家的问题 | 后台从哪里查 | 带回什么 |
|---|---|---|
| “计划开着，这款货怎么一点都没花？” | 先定位到商品行，读取商品状态和原因提示。全店托管核查是否在架、有库存。如抖音号绑定了渠道品，按该渠道品核对库存、价格和有效状态。多商品标准计划即使显示投放中，个别商品也可能受商品全域投放限制。 | 计划类型、商品 ID、抖音号、商品行提示、异常时段。有渠道品时补渠道标识。只有计划总状态时，先索取目标商品行。[商品全域常见问题](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8L8r) |
| “直播计划从开播就没量，要调目标吗？” | 对齐开播与计划启停时段，在当前计划及账户核对计划预算、账户预算和可用余额，再到全域日志核对目标调整时间。 | 当前状态或受限提示、异常起点及相关的一条操作记录。只需核实预算或余额是否受限时，商家可仅提供状态。[直播全域自查指引](https://school.jinritemai.com/doudian/web/articlev0/aJpkiwDNtWFK) |
| “这条新视频没跑，和老视频怎么比？” | 直播全域从对应全域计划详情找分创意表现。自查指引指出，常规 **数据 → 素材分析** 的报表不含直播全域数据。确认新旧素材对应同一计划、同一场次或可比时段，再读各自可见的展示和消耗。 | 素材标识、对比时段、原始行和是否做过追投。只有汇总行或列表找不到视频时，记录为未单列；行内明确显示 0 时才记零。[直播全域自查指引](https://school.jinritemai.com/doudian/web/articlev0/aJpkiwDNtWFK) · [直播全域投后复盘](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8fcn) |
| “昨晚这一次追投花了多少、出了几单？” | 在 **全域投放 → 计划数据概览** 找基础与调控数据。按任务对象、开始时间和类型匹配到具体追投，读取该任务可见的实际消耗与成交列。 | 有任务明细就保留该行的对象、起止时间、实际消耗及成交字段全名。只有调控合计就标为合计；追加预算另记。判断这笔钱值不值，先按[指标与归因](metrics-and-attribution.md)核对可比较的范围。[直播全域自查指引](https://school.jinritemai.com/doudian/web/articlev0/aJpkiwDNtWFK) |

## 查设置变更与历史数据

| 商家的问题 | 后台从哪里查 | 带回什么 |
|---|---|---|
| “昨天改过目标，怎么查当时的设置？” | 直播全域看 **全域投放 → 日志**；商品全域进入对应计划详情看“日志”。筛到商家所问的时段，找到对应对象和操作。 | 操作对象、日志时间、变更项目及页面披露的前后值。只有当前设置截图时，只记录当前值，向商家补要那条历史记录。[直播全域自查 SOP](https://school.jinritemai.com/doudian/web/articlev0/aJpkiwDNtWFK) · [商品全域计划管理说明](https://school.jinritemai.com/doudian/web/course-series/cJZHjLnhaLyw/cJZHjLnhaLywlJZJUawr8APt) |
| “全域计划升级乘方后，之前的数据去哪了？” | 先确认是从原计划升级，还是另外新建。**从原计划升级**时，到 **数据 → 乘方数据**，分区选“全域期间数据”，日期选原全域投放周期。查切换当天时，再看分小时趋势和切换记录。 | 升级方式、选中的数据分区、日期与切换时点。单独新建的计划需依据其实际关联记录查找历史。[千川乘方产品手册](https://school.jinritemai.com/doudian/web/articlev0/aJq691ZQLzS6) · [乘方 FAQ，第 10 问](https://school.jinritemai.com/doudian/web/articlev0/aJq5t8zZjhr5) |

**交给 Agent 的最小材料。** 优先用已有报表。截图或粘贴行保留页面标题、日期筛选、对象标识、原始列名和取数时间。无法导入千川格式时，直接在对话中贴目标行及表头。来自商家的材料注明“商家提供”，演示数字注明“模拟”，工具实际返回的报表注明查询来源。

拿到表后，字段和归因范围查[指标与归因](metrics-and-attribution.md)；需要解释成本变化、验证原因或决定下一步时，进入[千川高 CPA 诊断树](qianchuan-high-cpa.md)。

