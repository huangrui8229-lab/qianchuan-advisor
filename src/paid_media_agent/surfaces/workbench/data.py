"""Validated report imports and evidence computed with the shared metric engine."""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from paid_media_agent.domain.analysis import MetricSet
from paid_media_agent.domain.common import EntityType, Platform
from paid_media_agent.domain.metrics import PerformanceRow
from paid_media_agent.tools.compute import aggregate
from paid_media_agent.tools.normalize import normalize_rows

PLATFORMS = {
    "qianchuan": "巨量千川 · 标准投放",
    "google_ads": "Google Ads",
    "meta_ads": "Meta Ads",
    "reddit_ads": "Reddit Ads",
}
ALIASES = {
    "日期": "date",
    "day": "date",
    "date_start": "date",
    "计划id": "campaign_id",
    "广告系列id": "campaign_id",
    "计划名称": "campaign_name",
    "广告系列": "campaign_name",
    "campaign": "campaign_name",
    "消耗": "spend",
    "花费": "spend",
    "cost": "spend",
    "展示": "impressions",
    "曝光": "impressions",
    "展示次数": "impressions",
    "点击": "clicks",
    "点击次数": "clicks",
    "link_clicks": "clicks",
    "转化": "conversions",
    "转化数": "conversions",
    "成交数": "conversions",
    "orders": "conversions",
    "gmv": "value",
    "成交金额": "value",
    "conversion_value": "value",
    "revenue": "value",
}


# Standard paid-order plan report. Generic conversions and shop GMV have different meanings.
QC_ALIASES = {k: v for k, v in ALIASES.items() if v not in ("conversions", "value")}
QC_ALIASES.update(
    {
        "商品id": "product_id",
        "商品名称": "product_name",
        "实际消耗": "spend",
        "归因支付订单数": "paid_orders",
        "归因支付金额": "paid_gmv",
        "币种": "currency",
        "数据完整截止日": "data_complete_through",
    }
)
QC_TEMPLATE = "日期,计划ID,计划名称,商品ID,商品名称,实际消耗,归因支付订单数,展示次数,点击次数,归因支付金额,数据完整截止日"


def parse_report(content: bytes, filename: str, platform: str, currency: str) -> dict[str, Any]:
    if platform not in PLATFORMS or not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("请选择支持的平台和三位币种代码。")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("gb18030")
        except UnicodeDecodeError:
            raise ValueError("请将文件保存为 UTF-8 编码。") from None
    metadata: dict[str, Any] = {}
    if filename.lower().endswith(".csv"):
        reader = csv.DictReader(io.StringIO(text))
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers):
            raise ValueError("CSV 存在重复列名，请核对表头。")
        rows: Any = list(reader)
    elif filename.lower().endswith(".json"):
        source = json.loads(text)
        if isinstance(source, dict):
            metadata = source
            if (
                "qianchuan" in (platform, source.get("platform"))
                and source.get("platform", platform) != platform
            ):
                raise ValueError("文件与所选平台不一致。")
            platform = source.get("platform", platform)
            currency = source.get("currency", currency)
            rows = source.get("daily", source.get("rows"))
        else:
            rows = source
    else:
        raise ValueError("请上传 CSV 或 JSON 文件。")
    if (
        platform not in PLATFORMS
        or not isinstance(currency, str)
        or not re.fullmatch(r"[A-Z]{3}", currency)
    ):
        raise ValueError("文件中的平台或币种无效。")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 20000:
        raise ValueError("文件需要包含 1 至 20,000 行日粒度数据。")
    qc = platform == "qianchuan"
    if qc and currency != "CNY":
        raise ValueError("千川标准投放日报请选择人民币 CNY。")
    aliases = QC_ALIASES if qc else ALIASES
    product_names: dict[str, str] = {}
    cutoff = metadata.get("data_complete_through")
    cleaned = []
    campaigns: dict[str, dict[str, str]] = {}
    seen = set()
    for index, raw in enumerate(rows, start=2):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {index} 行需要是一个数据对象。")
        row = {}
        for key, value in raw.items():
            name = str(key).strip().lower()
            field = aliases.get(name, name)
            if qc and (key is None or field in row):
                raise ValueError(f"第 {index} 行列数或字段重复，请核对表头。")
            row[field] = value
        if qc:
            if "paid_orders" not in row:
                raise ValueError(
                    f"第 {index} 行缺少归因支付订单数列。值可留空，请勿用笼统的成交数代替。"
                )
            row["conversions"] = row["paid_orders"]
            row["value"] = row.get("paid_gmv")
            row_cutoff = row.get("data_complete_through")
            if row_cutoff:
                if cutoff and row_cutoff != cutoff:
                    raise ValueError("同一份报表的数据完整截止日必须一致。")
                cutoff = row_cutoff
        try:
            day = date.fromisoformat(str(row.get("date", "")).strip()).isoformat()
        except ValueError:
            raise ValueError(f"第 {index} 行日期应为 YYYY-MM-DD。") from None
        name = str(row.get("campaign_name") or row.get("campaign_id") or "").strip()
        if not name or len(name) > 200:
            raise ValueError(f"第 {index} 行需要计划名称或 campaign_id，最长 200 字。")
        campaign_id = str(row.get("campaign_id") or name).strip()
        if qc and (not str(row.get("campaign_id") or "").strip() or (day, campaign_id) in seen):
            raise ValueError(
                f"第 {index} 行需要唯一的日期和计划 ID。请使用单品计划日报，每个计划每天一行。"
            )
        if not campaign_id or len(campaign_id) > 200 or (day, campaign_id) in seen:
            raise ValueError(f"第 {index} 行存在重复的日期与计划，或计划 ID 过长。请先按日汇总。")
        seen.add((day, campaign_id))
        if row.get("currency") and row["currency"] != currency:
            raise ValueError(f"第 {index} 行币种与报表币种不同，请按币种分别上传。")
        record: dict[str, Any] = {"date": day, "campaign_id": campaign_id}
        campaign = {"id": campaign_id, "name": name, "status": "UNKNOWN"}
        if qc:
            pid = str(row.get("product_id") or "").strip()
            pname = str(row.get("product_name") or "").strip()
            if pid == "__all_plans__":
                raise ValueError(f"第 {index} 行商品 ID 使用了系统保留值。")
            if bool(pid) != bool(pname) or max(len(pid), len(pname)) > 200:
                raise ValueError(f"第 {index} 行商品 ID 与名称请同时提供；归属未知时两列都留空。")
            if campaign_id in campaigns and campaigns[campaign_id].get("product_id", "") != pid:
                raise ValueError(
                    f"第 {index} 行的计划在本报表中有多种商品归属，请按单品投放期间拆分。"
                )
            if pid:
                if product_names.setdefault(pid, pname) != pname:
                    raise ValueError(f"第 {index} 行同一商品 ID 对应了不同名称。")
                campaign.update(product_id=pid, product_name=pname)
                record.update(product_id=pid, product_name=pname)
        for metric in ("spend", "impressions", "clicks", "conversions", "value"):
            value = row.get(metric)
            if value is None or str(value).strip() in ("", "—", "-", "null", "None"):
                if metric == "spend":
                    raise ValueError(f"第 {index} 行缺少消耗 spend。")
                record[metric] = None
                continue
            try:
                literal = str(value).strip()
                if (
                    qc
                    and "," in literal
                    and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", literal)
                ):
                    raise InvalidOperation
                number = Decimal(literal.replace(",", ""))
                if not number.is_finite() or number < 0 or number > Decimal("1e15"):
                    raise InvalidOperation
                if (
                    metric in ("clicks", "impressions") or (qc and metric == "conversions")
                ) and number != number.to_integral_value():
                    raise InvalidOperation
            except InvalidOperation:
                raise ValueError(
                    f"第 {index} 行的 {metric} 应为有效非负数，曝光和点击须为整数。"
                ) from None
            record[metric] = int(number) if metric in ("clicks", "impressions") else str(number)
        cleaned.append(record)
        campaigns[campaign_id] = campaign
    timezone = str(metadata.get("timezone", "Asia/Shanghai"))
    try:
        ZoneInfo(timezone)
        complete = date.fromisoformat(str(cutoff or max(r["date"] for r in cleaned)))
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("JSON 中的时区或数据截止日期无效。") from None
    if complete < date.fromisoformat(min(r["date"] for r in cleaned)):
        raise ValueError("数据截止日期之前没有可分析的记录。")
    if qc and timezone != "Asia/Shanghai":
        raise ValueError("千川日报须按北京时间自然日导出。")
    return {
        **(
            {"cutoff_declared": bool(cutoff), "sample": metadata.get("sample") is True}
            if qc
            else {}
        ),
        "platform": platform,
        "currency": currency,
        "timezone": timezone,
        "account_id": "local-report",
        "campaigns": list(campaigns.values()),
        "daily": cleaned,
        "data_complete_through": complete.isoformat(),
    }


def performance_rows(dataset: dict[str, Any]) -> list[PerformanceRow]:
    names = {item["id"]: item["name"] for item in dataset["campaigns"]}
    rows, _ = normalize_rows(
        platform=Platform(dataset["platform"]),
        account_ref="selected-report",
        currency=dataset["currency"],
        timezone=dataset["timezone"],
        rows=dataset["daily"],
        entity_type=EntityType.CAMPAIGN,
        entity_names=names,
        data_complete_through=date.fromisoformat(dataset["data_complete_through"]),
    )
    return rows


def complete_metrics(rows: list[PerformanceRow]) -> MetricSet:
    result = aggregate(rows)
    # Partial source columns cannot be divided by a complete spend or click denominator.
    missing: dict[str, None] = {}
    dependencies = {
        "impressions": ("impressions", "ctr", "cpm"),
        "clicks": ("clicks", "ctr", "cpc", "cvr"),
        "conversions": ("conversions", "cvr", "cpa"),
        "conversion_value": ("conversion_value", "roas"),
    }
    for field, derived in dependencies.items():
        if not rows or any(getattr(row, field) is None for row in rows):
            missing.update(dict.fromkeys(derived))
    return result.model_copy(update=missing)


def evidence(dataset: dict[str, Any]) -> dict[str, Any]:
    rows = performance_rows(dataset)
    end = min(
        max(r.window.start for r in rows), date.fromisoformat(dataset["data_complete_through"])
    )
    start = end - timedelta(days=6)
    before = start - timedelta(days=7)
    current_rows = [r for r in rows if start <= r.window.start <= end]
    previous_rows = [r for r in rows if before <= r.window.start < start]
    current = complete_metrics(current_rows)
    previous = complete_metrics(previous_rows)
    campaigns = []
    for item in dataset["campaigns"]:
        selected = [r for r in current_rows if r.entity_ref == item["id"]]
        if selected:
            campaigns.append(
                {"name": item["name"], **complete_metrics(selected).model_dump(mode="json")}
            )
    campaigns.sort(key=lambda c: Decimal(c["spend"]), reverse=True)
    return {
        "current": current.model_dump(mode="json"),
        "previous": previous.model_dump(mode="json"),
        "window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "previous_start": before.isoformat(),
            "previous_end": (start - timedelta(days=1)).isoformat(),
        },
        "campaigns": campaigns,
        "currency": dataset["currency"],
        "platform": PLATFORMS[dataset["platform"]],
        "coverage": len({r.window.start for r in current_rows}),
        "previous_coverage": len({r.window.start for r in previous_rows}),
        "missing": [
            field
            for field in ("impressions", "clicks", "conversions", "conversion_value")
            if any(getattr(r, field) is None for r in current_rows)
        ],
    }


def rule_diagnosis(question: str, facts: dict[str, Any]) -> tuple[str, str]:
    from paid_media_agent.domain.format import (
        format_count,
        format_money,
        format_percent,
        format_ratio,
    )

    cur, prev = facts["current"], facts["previous"]
    currency = facts["currency"]

    def value(field: str) -> Decimal | None:
        return Decimal(cur[field]) if cur[field] is not None else None

    window = facts["window"]
    current_cpa = value("cpa")
    previous_cpa = Decimal(prev["cpa"]) if prev["cpa"] is not None else None
    lines = [
        f"已读取 {facts['platform']} 的 {window['start']} 至 {window['end']} 数据。",
        f"本期消耗 **{format_money(value('spend'), currency)}**，转化 **{format_count(value('conversions')) if value('conversions') is not None else '缺失'}**，CPA **{format_money(value('cpa'), currency) if value('cpa') is not None else '不可计算'}**。",
    ]
    if facts["coverage"] < 7 or facts["previous_coverage"] < 7:
        lines.append(
            f"本期覆盖 {facts['coverage']}/7 天，上期覆盖 {facts['previous_coverage']}/7 天。数据覆盖不完整，周期变化仅作排查线索。"
        )
    if facts["missing"]:
        lines.append("存在缺失指标，相关比率保留为空。请补充转化或收入记录，进一步核查业务效果。")
    if value("conversions") == 0:
        action = "核查转化追踪与回传延迟"
        lines.append(
            "本期记录的转化为 0，CPA 当前不可计算。建议先核查转化追踪、回传延迟及广告目标。"
        )
    elif previous_cpa is None or previous_cpa == 0 or current_cpa is None:
        action = "补齐比较周期与转化口径"
        lines.append("请补充上期转化数据及目标 CPA，建立可比基准后继续诊断。")
    else:
        change = current_cpa / previous_cpa - 1
        lines.append(f"相对上期，CPA 变化 **{format_percent(change)}**。")
        current_cpc, current_cvr = value("cpc"), value("cvr")
        cpc_up = (
            current_cpc is not None
            and prev["cpc"] is not None
            and current_cpc > Decimal(prev["cpc"])
        )
        cvr_down = (
            current_cvr is not None
            and prev["cvr"] is not None
            and current_cvr < Decimal(prev["cvr"])
        )
        if cvr_down:
            action = "排查点击到转化的流失"
            lines.append(
                f"点击后转化率为 **{format_percent(value('cvr')).removeprefix('+')}**，较上期下降。先检查追踪、页面或咨询入口的近期变化，再核对流量结构。具体原因需要额外证据。"
            )
        elif cpc_up:
            action = "核查点击成本与流量结构变化"
            lines.append(
                f"CPC 为 **{format_money(value('cpc'), currency)}**，较上期上升。建议按 Campaign 检查出价、流量结构和素材变化，确认成本上涨的来源。"
            )
        else:
            action = "核对目标 CPA 与业务回收"
            lines.append(
                "建议先将当前表现与同目标、同类型计划比较，再结合收入、毛利或新客目标判断下一步。"
            )
    if value("roas") is not None:
        lines.append(
            f"平台归因 ROAS 为 **{format_ratio(value('roas'))}**。判断是否值得继续投入，还需结合毛利、归因口径和业务目标。"
        )
    if "曝光" in question.lower() or "impression" in question.lower() or "ctr" in question.lower():
        lines.append(
            f"本期曝光 **{format_count(value('impressions')) if value('impressions') is not None else '缺失'}**，CTR **{format_percent(value('ctr')).removeprefix('+') if value('ctr') is not None else '不可计算'}**。可以按素材或人群补充更细粒度数据。"
        )
    lines.append("你这次广告希望带来下单还是咨询？目标 CPA 是多少，最近是否调整过出价或页面？")
    return "\n\n".join(lines), action
