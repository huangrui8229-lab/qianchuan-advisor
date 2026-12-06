"""Merchant-stated constraints for a single product or report. Amounts are never inferred from performance."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import Any

NUMBER = r"(?:\d{1,10}(?:\.\d{1,4})?|[零一二两三四五六七八九十百千点]+)"
MINIMUM = r"(?:至少|起码|不低于|不少于|不能低于|不得低于|最低|守住|底线|下限|目标)"
RETURN = r"(?:支付投产比?|投产比?|ROAS|ROI)"
FLOOR = re.compile(
    rf"(?:{RETURN}\s*(?:的)?\s*{MINIMUM}|{MINIMUM}\s*{RETURN}|每(?:花|投|投入)?\s*[一1]\s*[元块](?:钱|广告费)?\s*(?:也|都)?\s*{MINIMUM}\s*(?:要|能)?\s*(?:卖回|卖到|卖|收回|带回|带来|回收))"
    rf"\s*(?:是|为|要|达到|设为|保持在|在|到|到达|[:：=])?\s*(?P<n>{NUMBER})(?![\d.])",
    re.I,
)
TRIAL = re.compile(
    r"(?:测(?:试)?|试(?:试|投|一下)?|探索|对照).{0,14}素材|素材.{0,12}(?:试投|测一下|测试|对照|试一试)"
)
CAP = re.compile(
    rf"(?:最多|至多|不超过|不超|上限|封顶|限额|顶多)\s*(?:只|再|额外|多|可|能|愿意|可以|拿|用|加|花|出|投|试|给|是|为|到|[:：=])*\s*(?P<n>{NUMBER})\s*(?P<unit>元|块)|"
    rf"(?:拿|用|花|投)\s*(?P<allocated>{NUMBER})\s*(?:元|块)(?:钱)?\s*(?:来|去|用于)?\s*(?=(?:试|测))|"
    rf"(?:这次|本次|这轮|本轮)?(?:素材)?测试预算\s*(?:是|为|[:：=])?\s*(?P<budget>{NUMBER})\s*(?:元|块)|"
    rf"(?P<fixed>{NUMBER})\s*(?:元|块)(?:钱)?\s*(?:封顶|为上限|为限)"
)
BUDGET_QUESTION = re.compile(
    r"加(?:钱|量|预算|广告费)|多卖|放量|拓量|扩量|(?:怎么|如何|继续|要不要|还能|该不该)投|下一步|还值得|值不值|划不划算|达标|该怎么办|那明天呢"
)
CANCEL_FLOOR = re.compile(
    r"(?:取消|去掉|暂不设|不设|不要求)(?:这次的|这个|支付)?(?:投产|ROI|ROAS)(?:底线|目标|下限)?",
    re.I,
)
CANCEL_TRIAL = re.compile(
    r"(?:不再|先不|不想|不打算|取消|暂不|不)(?:做|再|去)?(?:测(?:试)?|试(?:投)?|探索)(?:新)?素材"
)
BARE = re.compile(rf"\s*(?P<n>{NUMBER})\s*(?P<unit>元|块|倍)?[。！!\s]*")
DIGITS = dict(zip("零一二三四五六七八九", "0123456789", strict=True)) | {"两": "2"}


def amount(raw: str) -> str | None:
    if len(raw) > 15:
        return None
    if raw[0].isascii():
        return format(Decimal(raw).normalize(), "f")
    whole, _, fraction = raw.partition("点")
    if any(c not in DIGITS for c in fraction) or len(fraction) > 4 or not whole:
        return None
    if all(c in DIGITS for c in whole):
        whole = "".join(DIGITS[c] for c in whole)
    else:
        total, digit, last = 0, "", 10000
        for char in whole:
            if char in DIGITS:
                if digit not in ("", "0"):
                    return None
                digit = DIGITS[char]
            else:
                scale = {"十": 10, "百": 100, "千": 1000}.get(char, 0)
                if not 0 < scale < last or (not digit and (total or scale != 10)):
                    return None
                total += int(digit or "1") * scale
                digit, last = "", scale
        if last > 10 and digit and "零" not in raw:
            return None  # 一百五 can stand for either 105 or 150.
        whole = str(total + int(digit or "0"))
    return format(
        Decimal(whole + "." + ("".join(DIGITS[c] for c in fraction) or "0")).normalize(), "f"
    )


def without_goal_amounts(text: str) -> str:
    return CAP.sub("", FLOOR.sub("", unicodedata.normalize("NFKC", text)))


def goal_scope_words(text: str) -> str:
    """Remove goal vocabulary for scope recognition, keeping unrecognised product names."""
    text = without_goal_amounts(text)
    return re.sub(
        r"\d+(?:\.\d+)?|[零一二两三四五六七八九十百千点]+|至少|最多|上限|不低于|愿意|想|新素材|素材|测试|试试|试投|试|拿|卖回|收回|带回|额外|多花|底线|守住|目标|放量|当前|现在|安排|再|只|换|设为|最低|到了|以|为|预算|加钱|全都|清除|重新|取消|上限|重设|试验|实验|用|改成|看看",
        "",
        text,
    )


def planning_goal(question: str, previous: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    text = unicodedata.normalize("NFKC", question)
    if re.search(r"(?:清除|清空|重置|取消)(?:之前的|原来的|所有|全部)?(?:投放|经营)?目标", text):
        return {}, False
    goal = dict(previous)
    if CANCEL_FLOOR.search(text):
        goal.pop("floor", None)
        if goal.get("pending") == "floor":
            goal.pop("pending")
    if CANCEL_TRIAL.search(text):
        for k in ("trial", "cap"):
            goal.pop(k, None)
        if goal.get("pending") == "cap":
            goal.pop("pending")
    trial = bool(TRIAL.search(text)) and not CANCEL_TRIAL.search(text)
    if trial:
        goal["trial"] = True
        if goal.get("pending") == "floor" and "floor" not in goal:
            goal.pop("pending")
    # Only explicit lower bounds and trial limits are actionable. Reject ranges,
    # percentages, foreign currency and conflicting numbers rather than guessing.
    for key, pattern in (("floor", FLOOR), ("cap", CAP)):
        if key == "cap" and not goal.get("trial"):
            continue
        if key == "floor" and CANCEL_FLOOR.search(text):
            continue
        matches = list(pattern.finditer(text))
        if not matches:
            continue
        values = set()
        for m in matches:
            raw = next(v for k, v in m.groupdict().items() if v is not None and k != "unit")
            value = amount(raw)
            clause = re.split(r"[，,。！？!?；;]", text[: m.start()])[-1]
            tail = text[m.end() :].lstrip()
            if (
                value is None
                or re.match(
                    r"(?:[%万千百美欧港日英~～至到\-]|[元块倍]?\s*(?:或|到|至|[-~～])\s*[\d一二三四五六七八九十]|美元|人民币以外)",
                    tail,
                )
                or re.search(
                    r"不是|并非|假设|比如|例如|原先|以前|原来|之前|如果|假如|昨天|上次", clause
                )
                or (
                    key == "cap"
                    and re.search(
                        r"每天|每日|一天|单日", clause + text[m.start() : m.end()] + tail[:4]
                    )
                )
                or re.search(r"(?:美元|美金|港币|欧元|USD|HKD)", text, re.I)
            ):
                value = None
            values.add(value)
        if len(values) == 1 and None not in values:
            goal[key] = values.pop()
            if goal.get("pending") == key:
                goal.pop("pending")
        else:
            goal.pop(key, None)
            goal["pending"] = key
    bare = BARE.fullmatch(text)
    pending = previous.get("pending")
    if bare and pending in ("floor", "cap") and (pending == "floor" or bare["unit"] != "倍"):
        val = amount(bare["n"])
        if val is not None:
            goal[pending] = val
            goal.pop("pending", None)
    if goal.get("trial") and "cap" not in goal and not goal.get("pending"):
        goal["pending"] = "cap"
    if (
        not goal
        and BUDGET_QUESTION.search(text)
        and re.search(r"多卖|放量|拓量|扩量|加预算|加钱", text)
    ):
        goal["pending"] = "floor"
    active = bool(goal) and (
        bool(
            FLOOR.search(text)
            or CAP.search(text)
            or trial
            or bare
            or BUDGET_QUESTION.search(text)
            or CANCEL_TRIAL.search(text)
            or CANCEL_FLOOR.search(text)
        )
    )
    return goal, active


def goal_label(goal: dict[str, Any]) -> str:
    labels = []
    if "floor" in goal:
        labels.append(f"每花 1 元至少卖回 {goal['floor']} 元")
    if goal.get("trial"):
        labels.append("试一条新素材" + (f"，最多花 {goal['cap']} 元" if "cap" in goal else ""))
    return "，".join(labels)


def floor_result(row: dict[str, Any], floor: str) -> bool | None:
    spend, paid = row["spend"], row["conversion_value"]
    if spend is None or paid is None or not Decimal(spend):
        return None
    return Decimal(paid) >= Decimal(spend) * Decimal(floor)
