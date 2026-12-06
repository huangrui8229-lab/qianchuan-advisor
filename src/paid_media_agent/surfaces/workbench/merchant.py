"""Shop-facing Qianchuan answers. Calculate comparisons before formatting them for display."""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from paid_media_agent.surfaces.workbench.planning import floor_result, goal_label
from paid_media_agent.surfaces.workbench.qianchuan import ALL_PLANS, ORDER_TERMS, requested_metric


def display(value: Decimal, places: int = 2) -> str:
    rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(rounded, "f").rstrip("0").rstrip(".") if places else str(rounded)


def snack_margins(root: Path) -> dict[str, tuple[Decimal, Decimal]]:
    """Read the demo's single authoritative Markdown cost table, in yuan per paid order."""
    card = root / "workspace/skills/company-context/SKILL.md"
    if not card.is_file():
        return {}
    section = card.read_text(encoding="utf-8").partition("## 模拟成本卡")[2].split("\n## ", 1)[0]
    rows = [
        line.strip().strip("|").split("|") for line in section.splitlines() if line.startswith("|")
    ]
    if len(rows) < 5:
        return {}
    names = [c.strip() for c in rows[0][1:]]
    values: list[list[Decimal]] = []
    required_costs = {
        "减：每个支付单平均分担的退款金额",
        "减：实际货品成本",
        "减：外包装",
        "减：商家承担的快递费",
        "减：平台交易服务费",
    }
    seen: set[str] = set()
    started = False
    for row in rows[2:]:
        label = row[0].strip()
        if label.startswith("买家实付"):
            if started:
                return {}
            started = True
        elif not started:
            continue  # The coupon above this line is already reflected in what the buyer paid.
        elif not (label.startswith("减：") or label.startswith("店主要求扣完广告后每单至少留下")):
            return {}
        if label in seen:
            return {}
        seen.add(label)
        try:
            numbers = [Decimal(cell.strip()) for cell in row[1:]]
        except InvalidOperation:
            return {}
        if len(numbers) != len(names) or any(not n.is_finite() or n < 0 for n in numbers):
            return {}
        values.append(numbers)
    if len(values) < 3 or not rows[-1][0].strip().startswith("店主要求扣完广告后每单至少留下"):
        return {}
    if not required_costs <= seen or len(set(names)) != len(names):
        return {}
    margins = {}
    for name, amounts in zip(names, zip(*values, strict=True), strict=True):
        before_ads = amounts[0] - sum(amounts[1:-1])
        margins[name] = (before_ads, amounts[-1])
    return margins


def product_economics(
    facts: dict[str, Any], margins: dict[str, tuple[Decimal, Decimal]]
) -> list[dict[str, str]]:
    results = []
    for product in facts["by_product"]:
        row = product["current"]
        if (
            product["name"] not in margins
            or row["conversions"] is None
            or not Decimal(row["conversions"])
        ):
            continue
        before_ads, goal = margins[product["name"]]
        actual = Decimal(row["spend"]) / Decimal(row["conversions"])
        after_ads = before_ads - actual
        results.append(
            {
                "name": product["name"],
                "target_cpa": display(before_ads - goal),
                "left": display(after_ads),
                "goal": display(goal),
                "gap": display(abs(goal - after_ads)),
                "status": "亏损" if after_ads < 0 else "未留够" if after_ads < goal else "达标",
            }
        )
    return results


def _movement(a: Any, b: Any) -> str:
    old, new = Decimal(a), Decimal(b)
    if old == new:
        return "持平"
    if old == 0:
        return "从零增加"
    return ("减少" if new < old else "增加") + display(abs(new - old) / old * 100, 1) + "%"


TABLE_FIELDS = {
    "spend": ("广告花费", "元"),
    "impressions": ("广告展示次数", "次"),
    "conversions": ("广告记下的支付订单", "单"),
    "cpa": ("平均每单广告费", "元"),
    "conversion_value": ("广告记下的支付金额", "元"),
    "roas": ("每 1 元广告费对应的支付金额", "元"),
}


def daily_table(
    facts: dict[str, Any], fields: tuple[str, ...] = ("spend", "conversions", "cpa")
) -> list[list[str]]:
    table = []
    for key in fields:
        label, unit = TABLE_FIELDS[key]
        before, after = facts["previous"][key], facts["current"][key]
        cells = []
        for value, row in ((before, facts["previous"]), (after, facts["current"])):
            if value is None:
                cells.append("算不出" if key in ("cpa", "roas") and row["row_count"] else "未提供")
            else:
                cells.append(
                    f"{display(Decimal(value), 0 if key in ('conversions', 'impressions') else 2)} {unit}"
                )
        table.append(
            [
                label,
                *cells,
                _movement(before, after) if before is not None and after is not None else "—",
            ]
        )
    return table


def _metric_answer(facts: dict[str, Any], question: str, metric: str) -> dict[str, Any]:
    name = "这份报表里的全部计划" if facts["product_id"] == ALL_PLANS else facts["product_name"]
    days = (facts["window"]["previous_start"], facts["window"]["start"])
    rows = (facts["previous"], facts["current"])
    orders = metric == "orders"
    fields: tuple[str, ...] = (
        ("conversions", "spend", "cpa") if orders else ("spend", "conversion_value", "roas")
    )
    if not orders and ORDER_TERMS.search(question):
        fields += ("conversions",)
    label = "广告记下的支付订单" if orders else "每花 1 元广告费，报表记下的支付金额"
    unit, key = ("单", "conversions") if orders else ("元", "roas")
    notes = [f"比较 {days[0]} 和 {days[1]}，只看所选广告计划。"]
    if not orders:
        notes.append(
            "支付投产用广告记下的支付金额除以同期广告花费。要看赚了多少钱，还要扣除货品、履约和退款等成本。"
        )
    limitations = []
    if not facts["cutoff_declared"]:
        limitations.append("报表没有注明哪天已统计完整，数字还可能更新。")
    if all(row["row_count"] for row in rows) and facts["current_plans"] != facts["previous_plans"]:
        limitations.append("两天有记录的计划不同，合计的变化会受计划范围影响。")
    if facts["unmapped_plans"] and facts["product_id"] != ALL_PLANS:
        limitations.append("有些计划没标商品，这里只算能对应到这款的记录。")
    incomplete, known = [], []
    for day, row in zip(days, rows, strict=True):
        if not row["row_count"]:
            reason = "超过报表截止日" if day > facts["data_complete_through"] else "缺少日报"
        elif not orders and Decimal(row["spend"]) == 0:
            reason = "广告花费是 0 元，每元广告的回报算不出来"
        elif row[key] is None:
            reason = "缺支付订单数" if orders else "缺广告对应的支付金额"
        else:
            known.append(f"{day}为 {display(Decimal(row[key]), 0 if orders else 2)} {unit}")
            continue
        incomplete.append(f"{day} {reason}")

    if metric == "order_return":
        headline = (
            f"{name}的日报记录的是付款结果，算下单投产还缺下单金额。两者会因下单后没付款而不同。"
        )
        action = "请补同一批计划、同一时段的下单金额，才能和下单投产目标比较。"
        if re.search(r"亏|赚|保本|利润", question):
            headline = "单凭下单投产，还判断不了这款货扣完费用能不能赚钱。"
            action = "先核对这批已付款订单扣掉退款、货品和发货费用后，每单还剩多少钱。"
    elif metric == "net_return":
        subject = "退款后的投产"
        action = "要核算退款后的回报，请补同一批订单扣除退款的成交金额。"
        if "利润" in question:
            subject = "按利润算的投产"
            action = "请补同一批订单扣除退款、货品和履约等成本后的收益。"
        elif "增量" in question:
            subject = "广告实际多带来的回报"
            action = "先看有没有同期可比、未投这批广告的对照组。"
        headline = f"{name}，只凭这份支付日报，算不出{subject}。表里展示的是付款时记下的金额。"
    elif incomplete:
        subject = "支付订单数" if orders else "支付投产"
        headline = f"{name}还比不了两天的{subject}。{'；'.join(incomplete)}。"
        if known:
            headline += f"能算的一天，{label}在{known[0]}。"
        if any(not row["row_count"] for row in rows):
            needed = "支付订单数" if orders else "广告花费和广告对应的支付金额"
            action = (
                f"请补缺少日期的{needed}，再决定明天的投放。"
                if "明天" in question
                else f"请补缺少日期的{needed}。"
            )
        elif any(row["conversions" if orders else "conversion_value"] is None for row in rows):
            action = (
                "请补上报表中空着的支付订单数。"
                if orders
                else "请补上报表中空着的广告支付金额，再看每元广告费对应多少销售额。"
            )
        else:
            action = "选一个有实际广告花费的日期作比较。"
    else:
        before, after = (Decimal(row[key]) for row in rows)
        old, new = (display(v, 0 if orders else 2) for v in (before, after))
        if before == after:
            change = f"两天都是 {new} {unit}。"
        elif old == new:
            change = f"两天约为 {new} {unit}，差额不到 0.01 {unit}。"
        else:
            verb = "增加到" if after > before else "减少到"
            change = f"从 {old} {unit}{verb} {new} {unit}。"
        headline = f"{name}，{label}{change}"
        if orders:
            lost = _orders_lost(facts)
            action = (
                lost[1]
                if lost and after < before
                else "把这两天的支付订单按时段对一下，看看变化集中在哪段。"
            )
        else:
            if before != after and rows[0]["spend"] == rows[1]["spend"]:
                headline += "两天广告花费一样，变化来自支付金额。"
            elif before != after and rows[0]["conversion_value"] == rows[1]["conversion_value"]:
                headline += "两天支付金额一样，变化来自广告花费。"
            action = (
                "和这款商品能保本的投产比一下，再决定下一笔预算。"
                if facts["product_id"] != ALL_PLANS
                else "先按商品对照各自的保本投产，再决定下一笔预算给哪款。"
            )
        if limitations:
            action = "先核实两天的统计范围和数据是否齐全，再用这个变化定预算。"
    return {
        "topic": metric,
        "headline": headline + "".join(limitations),
        "next_step": action,
        "details": notes,
        "rows": daily_table(facts, fields),
        "scope_note": "".join(limitations),
    }


def _orders_lost(facts: dict[str, Any]) -> tuple[str, str] | None:
    if facts["product_id"] != ALL_PLANS or facts["unmapped_plans"] or not facts["by_product"]:
        return None
    losses = []
    for p in facts["by_product"]:
        before, after = p["previous"]["conversions"], p["current"]["conversions"]
        if before is None or after is None or not p["same_plans"]:
            return None
        losses.append((Decimal(before) - Decimal(after), p))
    losses.sort(key=lambda item: item[0], reverse=True)
    total = sum(x[0] for x in losses)
    drop, product = losses[0]
    if total <= 0 or drop <= 0 or (len(losses) > 1 and drop == losses[1][0]):
        return None
    name = product["name"]
    explanation = f"这份报表合计少了 {total:.0f} 单，{name}从 {Decimal(product['previous']['conversions']):.0f} 单降到 {Decimal(product['current']['conversions']):.0f} 单，少了 {drop:.0f} 单。"
    if any(product[k]["clicks"] is None for k in ("previous", "current")):
        action = f"{explanation}先看{name}两天各有多少次点击，才能判断点击有没有变贵。"
    else:
        action = f"{explanation}先看{name}的逐款对比，核实订单减少发生在哪个环节。"
    return name, action


def planning_answer(facts: dict[str, Any], question: str) -> dict[str, Any]:
    goal = facts["goal"]
    target = facts["product_name"]
    current = facts["current"]
    view = _metric_answer(facts, question, "roas")
    floor = goal.get("floor")
    cap = goal.get("cap")
    result = floor_result(current, floor) if floor is not None else None
    if current["roas"] is None:
        actual = ""
    else:
        actual = f"{target}每花 1 元广告费，对应约 {display(Decimal(current['roas']))} 元支付金额。"
    if goal.get("pending") == "floor":
        headline = actual + "能不能加预算，取决于你至少希望卖回多少钱。"
        next_step = "每花 1 元广告费，你至少希望卖回多少钱？可以直接回一个数字。"
    elif floor is not None and result is None:
        headline = f"{target}暂时算不出是否达到了投产底线 {floor}，先别加预算。"
        if not current["row_count"]:
            next_step = f"请补 {facts['window']['start']} 的广告花费和广告对应的支付金额。"
        elif current["spend"] is not None and Decimal(current["spend"]) == 0:
            next_step = "这天广告花费为零，选一个有实际花费的完整日再判断。"
        else:
            next_step = "请补这款商品当天广告对应的支付金额。"
    elif view["scope_note"] and floor is not None:
        headline = actual + "先别按这个数加预算。"
        next_step = "先核对这款商品的计划和支付金额是否已经记全，再对照你的投产底线。"
    elif result is False:
        headline = actual + f"低于你要求的 {floor}，先别追加预算。"
        prev_cpc, cur_cpc = facts["previous"]["cpc"], current["cpc"]
        if prev_cpc is not None and cur_cpc is not None and Decimal(cur_cpc) > Decimal(prev_cpc):
            next_step = f"一次点击从 {display(Decimal(prev_cpc))} 元涨到 {display(Decimal(cur_cpc))} 元。先查两天各条素材的花费和点击，看涨价是否集中在其中一条。"
        else:
            next_step = "先核对同一批计划的花费和支付金额，找出差距主要集中在哪条计划。"
    elif goal.get("trial"):
        if cap is None:
            headline = f"可以给{target}安排一条新素材和原素材作对照。"
            next_step = "这次素材测试最多愿意花多少元？"
        elif Decimal(cap) == 0:
            headline = "这次测试的花费上限是 0 元，先不安排付费测试。"
            next_step = "先准备新素材，确定有可用的测试预算后再开测。"
        else:
            headline = f"给{target}试一条新素材，本次测试累计最多花 {cap} 元。"
            next_step = f"保留原素材作对照，尽量固定商品、人群和出价。测试累计花到 {cap} 元就停下来，按素材比较点击和支付订单。"
        if result is True:
            headline = actual + f"达到了你要求的 {floor}。" + headline
    else:
        headline = actual + f"这天达到了你要求的 {floor}，追加预算后的表现还要验证。"
        next_step = "先核对近期其他完整投放日是否也达到这条底线，再决定要拿多少钱试放量。"
    return {
        **view,
        "topic": "planning",
        "headline": headline + view["scope_note"],
        "next_step": next_step,
        "goal_label": goal_label(goal),
        "details": view["details"]
        + (
            ["这张日报按计划和商品统计。单条素材的花费、人群表现和出价改动，需要对应明细才能核实。"]
            if goal.get("trial")
            else []
        ),
    }


def delivery_answer(facts: dict[str, Any], metric: str) -> dict[str, Any]:
    target, day = facts["product_name"], facts["window"]["start"]
    before, current = facts["previous"], facts["current"]
    fields = ("spend", "impressions", "conversions")
    notes = ["展示按次数计算，同一个人可以看到多次。支付单数只统计所选报表记下的订单。"]
    scope = []
    if not facts["cutoff_declared"]:
        scope.append("报表未注明数据完整到哪天。")
    if facts["unmapped_plans"] and facts["product_id"] != ALL_PLANS:
        scope.append("这里只统计能对应到这款货的计划。")
    if (
        before["row_count"]
        and current["row_count"]
        and facts["previous_plans"] != facts["current_plans"]
    ):
        scope.append("两天有记录的计划不同，总数变化也会受统计范围影响。")
    if metric == "volume":
        headline = f"只凭“没量了”，还分不清{target}遇到的是哪种情况。"
        action = "你指的是广告花不出去钱、展示次数少了，还是钱照花却少卖了？"
    else:
        label, unit = TABLE_FIELDS[metric]
        value = current[metric]
        if value is None:
            headline = f"{target}在 {day} 的{label}还没有数据。"
            action = f"请补这一天同一投放范围的{label}。"
        else:
            actual = display(Decimal(value), 0 if metric == "impressions" else 2)
            headline = f"{day}，{target}的{label}是 {actual} {unit}。"
            if before[metric] is not None and facts["previous_plans"] == facts["current_plans"]:
                headline += f"与 {facts['window']['previous_start']} 相比，{label}{_movement(before[metric], value)}。"
            action = "先看当时的计划或商品状态，页面有没有提示暂停、余额不足或商品不可投？"
            if metric == "spend" and Decimal(value) > 0:
                action = "当天这批计划原本打算花多少钱？有了当天预算，才能核对实际花了多少比例。"
    scope_note = "".join(scope)
    return {
        "topic": metric,
        "headline": headline + scope_note,
        "next_step": action,
        "rows": daily_table(facts, fields),
        "details": notes,
        "scope_note": scope_note,
    }


def merchant_answer(facts: dict[str, Any], question: str) -> dict[str, Any]:
    metric = requested_metric(question)
    if metric in ("volume", "spend", "impressions"):
        return delivery_answer(facts, metric)
    if facts.get("planning_turn"):
        return planning_answer(facts, question)
    if metric == "worth" and not re.search(r"亏|赚|保本|利润|毛利", question):
        return {
            "topic": "worth",
            "headline": "可以先看每元广告费卖回多少钱，也可以算每单扣完费用还剩多少。",
            "next_step": "你想先看投产有没有达到目标，还是这款货扣掉广告费还能不能赚钱？",
            "rows": daily_table(facts),
            "details": ["算每单有没有赚钱，要用这家店这款货的退款和成本。"],
            "scope_note": "",
        }
    if metric in ("roas", "net_return", "order_return", "orders"):
        return _metric_answer(facts, question, metric)
    prev, cur = facts["previous"], facts["current"]
    name = "这份报表里" if facts["product_id"] == ALL_PLANS else facts["product_name"]
    notes = [
        f"比较的是 {facts['window']['previous_start']} 和 {facts['window']['start']}，只统计这份广告报表记下的支付订单。"
    ]
    notes.append("这里只比较两天。要判断是不是一直在变贵，还要看更多天的记录。")
    if facts["current_plans"] == facts["previous_plans"] and facts["current_plans"]:
        notes.append("两天统计的是同一批投放计划。")
    details = []
    unresolved = ""
    if not facts["cutoff_declared"]:
        unresolved = "当天订单可能还没记全。"
    if facts["previous_plans"] != facts["current_plans"]:
        unresolved += "两天有记录的计划不同。"
    if facts["unmapped_plans"]:
        notes.append("有计划没有标明商品，只能计入全部计划的合计。")
    if facts["cutoff_declared"]:
        notes.append(f"报表注明，支付订单已统计完整至 {facts['data_complete_through']}。")
    target = "这些计划" if facts["product_id"] == ALL_PLANS else name
    default_action = f"核对{target}两天的投放记录，找出从哪个时段开始变化。"
    topic = "daily"
    if prev["cpa"] is None or cur["cpa"] is None:
        missing = []
        for row, day in (
            (prev, facts["window"]["previous_start"]),
            (cur, facts["window"]["start"]),
        ):
            if row["cpa"] is not None:
                continue
            reason = (
                "缺少这天的日报"
                if not row["row_count"]
                else "没有填写支付单数"
                if row["conversions"] is None
                else "记录了 0 个支付订单"
            )
            missing.append(f"{day} {reason}")
        headline = "，".join(missing) + "，暂时算不出两天每单广告费的变化。"
        action = (
            "先补上缺少的日报或支付单数。"
            if any(not r["row_count"] or r["conversions"] is None for r in (cur, prev))
            else "先查没有支付订单的那一天有没有正常投放。"
        )
    else:
        old, new = Decimal(prev["cpa"]), Decimal(cur["cpa"])
        delta = new - old
        if delta == 0:
            headline = f"{name}平均每单广告费都是 {display(new)} 元。"
        elif abs(delta) < Decimal("0.005"):
            headline = f"{name}平均每单广告费变化不到 1 分钱。"
        else:
            headline = f"{name}平均每单{'多' if delta > 0 else '少'}花 {display(abs(delta))} 元，从 {display(old)} 元变为 {display(new)} 元。"
        spend_change = Decimal(cur["spend"]) - Decimal(prev["spend"])
        order_change = Decimal(cur["conversions"]) - Decimal(prev["conversions"])
        if spend_change < 0 and order_change < 0 and delta > 0:
            explanation = "广告花得少了，但订单掉得更快，每单摊到的广告费就高了。"
        elif spend_change == 0 and order_change != 0:
            explanation = "两天花的钱一样，" + (
                "第二天收到了更少的订单。" if order_change < 0 else "第二天收到了更多的订单。"
            )
        elif order_change == 0 and spend_change != 0:
            explanation = "两天的支付单数一样，" + (
                "第二天广告花得更多。" if spend_change > 0 else "第二天广告花得更少。"
            )
        else:
            explanation = f"广告花费{_movement(prev['spend'], cur['spend'])}，支付订单{_movement(prev['conversions'], cur['conversions'])}。"
        if re.search(r"为什么|为何|什么原因|怎么会|怎么变贵", question):
            headline = explanation + headline
        else:
            headline += explanation
        lost = _orders_lost(facts)
        if lost:
            action = lost[1]
        elif any(r["clicks"] is None for r in (prev, cur)):
            action = f"先看{target}这两天各有多少次点击。目前还分不出是点击变贵了，还是点进来后下单的人少了。"
        else:
            action = default_action
    if unresolved:
        headline += unresolved
        action = "先确认两天记录的计划和订单是否齐全，再决定要不要调整投放。"
    economics = facts.get("economics", [])
    if re.search(
        r"还能投|还能不能投|继续投|还投|停投|值得投|要不要投|亏|赚|利润|保本|留够|达标|目标线|超标",
        question,
    ):
        topic = "economics"
        if economics:
            decisions = []
            for item in economics:
                if item["status"] == "亏损":
                    note = f"每单亏 {display(abs(Decimal(item['left'])))} 元"
                elif item["status"] == "未留够":
                    note = f"每单还剩 {item['left']} 元，离店主目标差 {item['gap']} 元"
                else:
                    note = f"每单还剩 {item['left']} 元，达到了留 {item['goal']} 元的目标"
                decisions.append(f"{item['name']}{note}")
                details.append(
                    f"{item['name']}要留够 {item['goal']} 元，每单最多可花 {item['target_cpa']} 元广告费。"
                )
            headline = "按模拟店铺成本卡估算，" + "；".join(decisions[:2]) + "。" + unresolved
            action = "先确认这批货的进价、优惠和运费是否与成本卡一致，再按款决定预算。"
        else:
            headline = f"单凭{target}的广告费，还判断不了每单有没有赚到钱。"
            topic = "context"
            action = "这款商品扣掉货品、优惠和发货等成本后，每单在投广告前能剩多少钱？"
    elif re.search(r"双十[一二]|活动|大促|优惠券|店铺券|周末|周六的缘故", question):
        topic = "context"
        if re.search(r"没参加|未参加|没报名|才生效|开始生效|才能用|才可以用|没发券", question):
            action = "把两天相同时段的花费和支付单数放在一起看，核实变化是从什么时候开始的。"
        else:
            action = (
                f"能帮我确认一下{name}当天参加的活动，以及这款优惠券是否可用、几点开始能用吗？"
                if facts["product_id"] != ALL_PLANS
                else "这两天哪款商品实际参加了活动，优惠是从几点开始的？"
            )
    elif re.search(
        r"点击|流量|素材|直播|优惠|券|退款|投产|ROI|曝光|预算|出价|转化率|为什么是|刚才|你说|已经|怎么查|在哪看|目标是",
        question,
        re.I,
    ) or not re.search(r"CPA|每单|一单|贵|便宜|花费|订单|单量|两天|比较|成本", question, re.I):
        topic = "context"
    if any(r["conversion_value"] is None for r in (prev, cur)):
        notes.append("日报缺少广告对应的支付金额，只凭这张表算不出每花一元广告费带来多少销售额。")
    if facts["current"]["cpc"] is not None and facts["previous"]["cpc"] is not None:
        old_click, new_click = (display(Decimal(r["cpc"])) for r in (prev, cur))
        notes.append(
            f"平均每次点击费用，两天分别为 {old_click} 元和 {new_click} 元。点击价格本身不能解释顾客为什么下单。"
        )
    if any(r["clicks"] is None for r in (prev, cur)):
        notes.append("报表缺少点击数，无法据此确定点击涨价或商品页面流失。")
    if (
        cur["conversions"] is not None
        and cur["spend"] is not None
        and Decimal(cur["conversions"]) > 0
    ):
        extra = Decimal(cur["spend"]) / (Decimal(cur["conversions"]) + 1)
        details.append(
            f"只作试算：如果当天花费相同，多记 1 单，平均每单广告费会是 {display(extra)} 元。"
        )
    return {
        "topic": topic,
        "headline": headline,
        "next_step": action,
        "details": notes + details,
        "rows": daily_table(facts),
        "scope_note": unresolved,
    }


def incorporate_model(view: dict[str, Any], raw: str) -> dict[str, Any]:
    """Keep one legible action. Malformed or verbose provider replies use the verified summary."""
    if view["topic"] in (
        "roas",
        "orders",
        "net_return",
        "order_return",
        "planning",
        "worth",
        "volume",
        "spend",
        "impressions",
    ):
        return view
    try:
        value = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        return view
    if not isinstance(value, dict):
        return view

    def short(key: str, limit: int) -> str:
        line = value.get(key)
        if not isinstance(line, str) or not 0 < len(line.strip()) <= limit:
            return ""
        if re.search(
            r"[`|#\n\r]|[a-zA-Z]+_[a-zA-Z_]+|(?:conversions|null|true|false|impressions|__all_plans__)|\d+\.\d{4,}|口径核对",
            line,
            re.I,
        ):
            return ""
        return line.strip()

    # For daily cost and demo profitability, the verified headline/action already answer
    # the question. For a different question use the model's contextual answer.
    detail = short("detail", 140)
    if detail and not re.search(r"[0-9]|请提供|请确认", detail) and detail not in view["details"]:
        view = {**view, "details": [*view["details"], detail]}
    if view["topic"] == "context":
        head, action = short("headline", 160), short("next_step", 140)
        if (
            head
            and not head.startswith(("已核实", "结论先行"))
            and action
            and action.count("？") + action.count("?") <= 1
        ):
            return {
                **view,
                "headline": head
                + (view.get("scope_note", "") if view.get("scope_note", "") not in head else ""),
                "next_step": action,
            }
    return view
