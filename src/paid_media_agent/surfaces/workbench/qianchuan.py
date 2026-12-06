"""Read-only comparisons of attributed paid orders in a single standard-delivery report."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from paid_media_agent.domain.common import Platform
from paid_media_agent.domain.metrics import PerformanceRow
from paid_media_agent.surfaces.workbench.data import PLATFORMS, complete_metrics, performance_rows
from paid_media_agent.surfaces.workbench.planning import (
    BARE,
    goal_scope_words,
    planning_goal,
    without_goal_amounts,
)
from paid_media_agent.tools.catalog import (
    AuthorizedToolCatalog,
    LocalPolicy,
    PlatformPolicy,
    RawTool,
    build_authorized_catalog,
)

ALL_PLANS = "__all_plans__"
WEEKDAYS = "一二三四五六日"
# A named weekday is a daily request; “上周一共” and “上周日均” still refer to a week.
NAMED_WEEKDAY = re.compile(
    r"(?:上上?|这|本|下)个?(?:周|星期|礼拜)(?:的)?(?:周|星期|礼拜)?"
    r"(?:[二三四五六天]|一(?!共|单|直|整|周|次|款|起|样)|日(?!均|平均|报))"
)
PERIOD_REQUEST = re.compile(
    r"(?:上上?|本|这|下|整|每|近|过去|[一二两三四五六七八九十半\d]+)\s*个?\s*(?:周|星期|礼拜)"
    r"(?!前|后|装)|(?:上|本|这|下|整|每)个?月(?!\d{1,2}[日号])|"
    r"(?:按周|按月|(?:周|月)的?(?:报|度|均|平均|累计|汇总|合计|总计|趋势|总消耗|总花费))|"
    r"(?:最近|近|过去|连续|这)\s*(?:[三四五六七八九十百]+|[3-9]|\d{2,})\s*[天日]|"
    r"(?:[三四五六七八九十百]+|[3-9]|\d{2,})\s*天(?!前|后|无理由|发货|保质期)"
)
WEEKDAY_SPAN = re.compile(
    r"(?:周|星期|礼拜)([一二三四五六日天])\s*[到至~～—]\s*(?:周|星期|礼拜)?([一二三四五六日天])"
)
# Report dates written as an interval ask for all intervening days; “和/对比” selects endpoints.
CALENDAR_DAY = r"(?:(?:(\d{4})[-/.年])?(\d{1,2})[-/.月])?(\d{1,2})(?:日|号)?"
DATE_SPAN = re.compile(
    rf"(?<!\d){CALENDAR_DAY}\s*(?:到|至|~|～|—|–|(?<=[日号])-|-(?=\s*\d{4}-))\s*{CALENDAR_DAY}(?![\d元块单%])"
)
PERIOD_LIMIT = "当前只能比较两个北京时间自然日，算不出这段时间的总数、日均或趋势。如果想看单日差异，请改问具体哪两天、哪项指标。"


RETURN_NAMES = re.compile(r"(?<![a-z])(?:roi|roas|roy)(?![a-z])|投产比?|投入产出比?|广告回报", re.I)
PER_YUAN = re.compile(
    r"(?:每\s*(?:花|投入?)?|花|投)\s*[一1]\s*[元块].{0,20}(?:卖|收回|销售额|成交额|支付金额|回收)"
)
ORDER_TERMS = re.compile(
    r"订单|单量|支付单数|成交单数|多少单|没(?:什么|几|有)?单|少了几单|少卖|少单|单(?:子)?少了|出了几单"
)
DELIVERY_TERMS = re.compile(
    r"(?P<spend>花不出去|花不动|花不完|零消耗|没(?:有)?消耗)|"
    r"(?P<impressions>(?:曝光|展现|展示)(?:次数|量)?(?:突然)?(?:变少|减少|下降|少了|掉了)|没(?:有)?(?:曝光|展现|展示))|"
    r"(?P<volume>没量|不起量|掉量|跑不动|跑不出量)"
)


def _requests_period(question: str) -> bool:
    text = without_goal_amounts(question)
    if PERIOD_REQUEST.search(NAMED_WEEKDAY.sub("", text)):
        return True
    for span in WEEKDAY_SPAN.finditer(text):
        start_weekday, end_weekday = (
            WEEKDAYS.index(part.replace("天", "日")) for part in span.groups()
        )
        if (end_weekday - start_weekday) % 7 > 1:
            return True
    for span in DATE_SPAN.finditer(text):
        if not any(unit in span[0] for unit in ("月", "日", "号", "-", "/", ".")):
            continue
        year_a, month_a, day_a, year_b, month_b, day_b = span.groups()
        # Without an explicit year a leap year lets Feb 28/29 remain a possible day pair.
        start_year = int(year_a or year_b or 2000)
        start_month = int(month_a or month_b or 1)
        end_month = int(month_b or start_month)
        try:
            start = date(start_year, start_month, int(day_a))
            end_year = int(year_b) if year_b else start_year + (end_month < start_month)
            end = date(end_year, end_month, int(day_b))
        except ValueError:
            return True
        if (end - start).days not in (0, 1):
            return True
    return False


def requested_metric(question: str) -> str | None:
    """Identify the business measure requested by a standard-delivery shop."""
    if RETURN_NAMES.search(question) or PER_YUAN.search(question):
        if re.search(
            r"下单(?:金额)?\s*(?:ROI|ROAS|投产)|(?:ROI|投产比?)\s*[（(]?下单", question, re.I
        ):
            return "order_return"
        if re.search(
            r"净成交|净支付|净投产|净\s*ROI|(?:利润|增量)\s*(?:ROI|投产)|扣(?:除|掉)?退款后",
            question,
            re.I,
        ):
            return "net_return"
        if not re.search(
            r"(?:目标\s*(?:ROI|投产)|(?:ROI|投产比?)\s*目标).{0,8}(?:设置|设得|怎么设|设多少|调高|调低)",
            question,
            re.I,
        ):
            return "roas"
    if ORDER_TERMS.search(question) and not re.search(
        r"每单|一单.{0,4}(?:贵|便宜|花|成本)|CPA|成本|还能投|继续投|保本|利润|活动|优惠券|退款|取消",
        question,
        re.I,
    ):
        return "orders"
    delivery = DELIVERY_TERMS.search(question)
    if delivery and not re.search(r"每单|一单|CPA", question, re.I):
        # Prefer the named measure over a generic “没量” in the same question.
        return next(
            (m.lastgroup for m in DELIVERY_TERMS.finditer(question) if m.lastgroup != "volume"),
            "volume",
        )
    if re.search(r"值不值|划不划算", question):
        return "worth"
    return None


def _report_wide_question(question: str) -> bool:
    # Only infer report totals for generic wording. Unknown product names must stay ambiguous.
    text = re.sub(
        r"\d{4}-\d{2}-\d{2}|\d{1,2}月\d{1,2}[日号]?|(?:周|星期)[一二三四五六日天]", "", question
    )
    text = DELIVERY_TERMS.sub(" ", RETURN_NAMES.sub(" ", text))
    return not re.sub(
        r"值不值|划不划算|曝光|展示|展现|钱照花|钱还在花|却|但是|少卖|单子少了|单少了|"
        r"订单|下单|支付|成交|一单|几单|多少单|单数|单量|没什么单|没几单|没单|"
        r"净成交|净支付|净|增量|利润|每|花|投入|一元|1元|一块|1块|[1一]|元|块|钱|"
        r"广告费|广告|花费|带来|带回|对应|销售额|成交额|金额|卖|收回|赚|亏|"
        r"帮忙|帮我|你|我|给|店里|这份报表|报表里|最近|今天|今日|昨天|昨日|明天|这两天|当天|"
        r"对比|相比|比较|比|跟|和|与|数据|看看|看一下|看|感觉|一下|"
        r"怎么|如何|什么|哪些|多少|涨|降|升|跌|少|多|变化|变|增加|减少|正常|情况|高|低|不|好|"
        r"怎么样|样|表现|是否|有没有|继续|应该|该|要|加|预算|投放|投|还|能|有|是|的|了|呢|吗|啊|"
        r"[\s，,。.!！?？、：:；;]",
        "",
        text,
        flags=re.I,
    )


def products(dataset: dict[str, Any]) -> dict[str, str]:
    return {c["product_id"]: c["product_name"] for c in dataset["campaigns"] if c.get("product_id")}


def select_product(
    dataset: dict[str, Any], question: str, selected: str | None, prior: str | None
) -> str:
    choices = products(dataset)
    matches = [pid for pid, name in choices.items() if name in question]
    planning = planning_goal(question, {})[1]
    if planning and (
        len(matches) > 1 or (matches and selected is not None and selected not in matches)
    ):
        raise ValueError("请一次为一款商品设定目标，并确认问题里的商品与商品栏选择一致。")
    if selected is not None:
        if selected == ALL_PLANS or selected in choices:
            return selected
        raise ValueError("所选商品不在当前报表中。")
    if any(word in question for word in ("全店", "全部计划", "整份报表")):
        return ALL_PLANS
    if not matches and planning:
        if _report_wide_question(goal_scope_words(question)):
            return prior if prior is not None and prior in choices else ALL_PLANS
        raise ValueError("请确认这次投放目标针对哪款商品，也可以在商品栏选择全部计划。")
    if len(matches) == 1:
        return matches[0]
    if (
        prior in matches
        and len(matches) > 1
        and not any(word in question for word in ("分别", "哪款", "两款", "对比"))
    ):
        return str(prior)
    if not matches and prior and (prior in choices or prior == ALL_PLANS):
        if not requested_metric(question) or _report_wide_question(
            re.sub(r"这一款|这款(?:商品)?|刚才那款|它", "", question)
        ):
            return prior
    if (
        len(matches) > 1
        and set(matches) == set(choices)
        and len(set(choices.values())) == len(choices)
        and all(c.get("product_id") for c in dataset["campaigns"])
    ):
        return ALL_PLANS
    if not matches and requested_metric(question) and _report_wide_question(question):
        return ALL_PLANS
    if not matches and re.fullmatch(
        r"(?:最近|这两天)?\s*(?:CPA|平均每单广告费|每单广告费|一单)\s*(?:为什么|怎么)?(?:上涨|变贵|贵了|涨了)(?:了|呢|吗)?[？?。！!]*(?:请核对统计口径并给出排查顺序。)?",
        question.strip(),
        re.I,
    ):
        return ALL_PLANS
    if not choices:
        raise ValueError(
            "这份报表没有商品归属。可选“全部计划”查看计划合计，逐款诊断需补商品 ID 和名称。"
        )
    raise ValueError("请选择要核对的商品；同名商品按 ID 区分。也可以选择“全部计划”查看合计。")


def comparison_days(
    question: str,
    available: list[date],
    day: date | None,
    baseline: date | None,
    prior: dict[str, Any],
) -> tuple[date, date]:
    if day is not None or baseline is not None:
        if day is None or baseline is None:
            raise ValueError("请同时选择对比日和观察日。")
    else:
        found = {
            date.fromisoformat(s)
            for s in re.findall(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}\b", question, re.ASCII)
        }
        for month, number in re.findall(r"(?<!\d)(\d{1,2})月(\d{1,2})[日号]?", question):
            years = {d.year for d in available if d.month == int(month) and d.day == int(number)}
            if len(years) != 1:
                raise ValueError("请在日期栏指定含年份的两天。")
            found.add(date(years.pop(), int(month), int(number)))
        weekdays = re.findall(r"(?:周|星期|礼拜)([一二三四五六日天])", question)
        for weekday in weekdays:
            index = WEEKDAYS.index(weekday.replace("天", "日"))
            if any(d.weekday() == index for d in found):
                continue
            candidates = [d for d in available if d.weekday() == index]
            if len(candidates) != 1:
                raise ValueError("报表中这个星期几对应的日期不唯一或缺失，请在日期栏指定两天。")
            found.add(candidates[0])
        if (
            re.search(
                r"上周|下周|上个月|本周|本月|上月|最近[一二三四五六七八九十两0-9]+[周天日]|上星期|上礼拜|前天|周末|\d{1,2}[/.-]\d{1,2}",
                re.sub(r"\d{4}-\d{2}-\d{2}", "", without_goal_amounts(question)),
            )
            and not found
        ):
            raise ValueError("当前千川日报入口比较两个自然日，请在日期栏指定要核对的两天。")
        if re.search(r"今天|今日|昨天|昨日", question):
            today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
            if re.search(r"今天|今日", question):
                found.add(today)
            if re.search(r"昨天|昨日", question):
                found.add(today - timedelta(days=1))
        if len(found) > 2:
            raise ValueError("当前入口一次比较两天，请指定对比日和观察日。")
        if found:
            day = max(found)
            if day == date.min:
                raise ValueError("此日期之前没有可比较的日期。")
            baseline = min(found) if len(found) == 2 else day - timedelta(days=1)
        elif prior and not any(token in question for token in ("今天", "昨天", "最新")):
            day, baseline = (
                date.fromisoformat(prior["start"]),
                date.fromisoformat(prior["previous_start"]),
            )
        else:
            day = max(available)
            if day == date.min:
                raise ValueError("此日期之前没有可比较的日期。")
            baseline = day - timedelta(days=1)
    if baseline >= day:
        raise ValueError("对比日应早于观察日。")
    return day, baseline


def comparison(
    dataset: dict[str, Any],
    question: str = "",
    product_id: str | None = None,
    day: date | None = None,
    baseline: date | None = None,
    prior: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # The form can submit two dates (and a follow-up can inherit two). Check the
    # requested period before either of those defaults or product selection.
    if _requests_period(question):
        raise ValueError(PERIOD_LIMIT)
    prior = prior or {}
    pid = select_product(dataset, question, product_id, prior.get("product_id"))
    campaigns = [c for c in dataset["campaigns"] if pid == ALL_PLANS or c.get("product_id") == pid]
    ids = {c["id"] for c in campaigns}
    cutoff = date.fromisoformat(dataset["data_complete_through"])
    rows = [
        r for r in dataset["daily"] if r["campaign_id"] in ids and r["date"] <= cutoff.isoformat()
    ]
    available = sorted({date.fromisoformat(r["date"]) for r in rows})
    if not available:
        raise ValueError("该商品在报表截止日前没有记录。")
    date_question = (
        "" if prior.get("goal", {}).get("pending") and BARE.fullmatch(question) else question
    )
    day, baseline = comparison_days(
        date_question, available, day, baseline, prior.get("window", {})
    )
    if day > cutoff and not requested_metric(question):
        raise ValueError(f"所选日期超过报表截止日 {cutoff}，请补充日报或选择其他日期。")
    dates = {day.isoformat(), baseline.isoformat()}
    normalized = performance_rows({**dataset, "daily": [r for r in rows if r["date"] in dates]})
    matched = [r for r in normalized if r.window.start == day]
    previous = [r for r in normalized if r.window.start == baseline]

    def metrics(items: list[Any]) -> dict[str, Any]:
        result = complete_metrics(items).model_dump(mode="json")
        if not items:
            result["spend"] = None
        return result

    # Only compare rows from these two days and the product selected for this turn.
    daily_by_product: dict[str, dict[date, list[PerformanceRow]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in normalized:
        key = row.source_fields.get("product_id")
        if isinstance(key, str):
            daily_by_product[key][row.window.start].append(row)
    names = products(dataset)
    per_product = []
    for key, daily in daily_by_product.items():
        before, after = daily[baseline], daily[day]
        per_product.append(
            {
                "product_id": key,
                "name": names[key],
                "previous": metrics(before),
                "current": metrics(after),
                "same_plans": {r.entity_ref for r in before} == {r.entity_ref for r in after},
            }
        )
    unmapped = any(not c.get("product_id") for c in dataset["campaigns"])
    return {
        "product_id": pid,
        "product_name": "全部计划" if pid == ALL_PLANS else products(dataset)[pid],
        "platform": PLATFORMS["qianchuan"],
        "currency": dataset["currency"],
        "window": {
            "start": day.isoformat(),
            "end": day.isoformat(),
            "previous_start": baseline.isoformat(),
            "previous_end": baseline.isoformat(),
        },
        "coverage": int(bool(matched)),
        "previous_coverage": int(bool(previous)),
        "expected_days": 1,
        "by_product": per_product,
        "current": metrics(matched),
        "previous": metrics(previous),
        "current_plans": sorted({r.entity_ref for r in matched}),
        "previous_plans": sorted({r.entity_ref for r in previous}),
        "unmapped_plans": unmapped,
        "cutoff_declared": dataset["cutoff_declared"],
        "data_complete_through": cutoff.isoformat(),
    }


def comparison_catalog() -> AuthorizedToolCatalog:
    # This tool is bound to the local report and selection for one turn only.
    platform = Platform.QIANCHUAN
    tool = RawTool(
        platform=platform.value,
        name="get_product_daily_comparison",
        description="分别读取所选商品在对比日和观察日的消耗、归因支付订单及指标，只含这两个自然日。金额为人民币元。",
        input_schema={
            "type": "object",
            "properties": {"account_id": {"type": "string"}},
            "required": ["account_id"],
            "additionalProperties": False,
        },
        annotations={"readOnlyHint": True, "destructiveHint": False},
        source_endpoint="local-report://qianchuan",
    )
    policy = LocalPolicy(
        platforms=(PlatformPolicy(platform=platform, account_arg_names=("account_id",)),)
    )
    breakdown = tool.model_copy(
        update={
            "name": "get_product_breakdown",
            "description": "按商品读取本次两天的广告花费、支付订单、每单广告费及可用的模拟成本测算。每次最多返回十款。",
            "input_schema": {
                "type": "object",
                "properties": {
                    "account_id": {"type": "string"},
                    "offset": {"type": "integer", "minimum": 0},
                },
                "required": ["account_id"],
                "additionalProperties": False,
            },
        }
    )
    return build_authorized_catalog([tool, breakdown], policy=policy, source="local-report")
