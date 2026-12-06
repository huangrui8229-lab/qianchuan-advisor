"""Imports must reach diagnosis and actions without losing nulls or selecting other reports."""

from __future__ import annotations

import json
import shutil
from importlib import resources
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from paid_media_agent.config import PROVIDER_DEFAULT_KEYS
from paid_media_agent.surfaces.workbench.app import create_workbench
from paid_media_agent.surfaces.workbench.data import evidence, parse_report, rule_diagnosis


@pytest.fixture
def workbench_root(tmp_path: Path, project_root: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in (
        *PROVIDER_DEFAULT_KEYS.values(),
        "PAID_MEDIA_MODEL",
        "PAID_MEDIA_MODEL_API_KEY_ENV",
    ):
        monkeypatch.delenv(key, raising=False)
    shutil.copy(project_root / "instructions.md", tmp_path / "instructions.md")
    shutil.copytree(project_root / "config", tmp_path / "config")
    shutil.copytree(
        project_root / "workspace/skills",
        tmp_path / "workspace/skills",
        ignore=shutil.ignore_patterns("company-context"),
    )
    context = tmp_path / "workspace/skills/company-context"
    context.mkdir()
    shutil.copy(project_root / "examples/snack-demo-costs.md", context / "SKILL.md")
    (tmp_path / "skills").symlink_to("workspace/skills", target_is_directory=True)
    return tmp_path


def test_upload_chat_action_and_restart(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    initial = client.get("/api/state").json()
    assert initial["mode"] == "rules"
    assert [d["id"] for d in initial["datasets"]] == ["sample-qianchuan"]
    report = "日期,计划名称,消耗,曝光,点击,转化数\n2026-11-29,新客计划,10,100,5,1\n2026-11-30,新客计划,20,200,10,2\n"
    upload = client.post("/api/uploads", files={"file": ("自己的报表.csv", report.encode())})
    assert upload.status_code == 200, upload.text
    dataset_id = upload.json()["id"]
    detail = client.get(f"/api/datasets/{dataset_id}").json()
    assert detail["evidence"]["current"]["spend"] == "30.000000"
    assert detail["evidence"]["current"]["cpa"] == "10.000000"
    assert detail["evidence"]["current"]["roas"] is None
    body = {"text": "CPA 怎么样", "dataset_id": dataset_id, "request_id": str(uuid4())}
    result = client.post("/api/chat", json=body)
    assert result.status_code == 200, result.text
    answer = result.json()
    assert "30.00 USD" in answer["message"]["text"]
    assert not answer["message"]["sample"]
    assert client.post("/api/chat", json=body).json()["message"]["id"] == answer["message"]["id"]
    conversation_id = answer["conversation"]["id"]
    wrong_report = client.post(
        "/api/chat",
        json={**body, "conversation_id": conversation_id, "dataset_id": "sample-qianchuan"},
    )
    assert wrong_report.status_code == 409
    action = {
        "message_id": answer["message"]["id"],
        "conversation_id": conversation_id,
        "title": "检查追踪",
        "review_date": "2026-12-07",
    }
    saved = client.post("/api/actions", json=action).json()
    assert client.post("/api/actions", json=action).json()["id"] == saved["id"]
    assert (
        client.patch(f"/api/actions/{saved['id']}", json={"status": "completed"}).status_code == 200
    )
    restarted = TestClient(create_workbench(workbench_root))
    state = restarted.get("/api/state").json()
    assert len(state["conversations"]) == 1
    assert state["actions"][0]["status"] == "completed"
    assert len(restarted.get(f"/api/conversations/{conversation_id}").json()["messages"]) == 2
    shop = restarted.get("/api/state?platform=qianchuan").json()
    assert [d["id"] for d in shop["datasets"]] == ["sample-qianchuan"]
    assert shop["conversations"] == [] and shop["actions"] == []


def test_partial_metrics_and_zero_baseline() -> None:
    rows = [
        {"date": "2026-11-22", "campaign_id": "a", "spend": "0", "conversions": "2", "clicks": 10},
        {"date": "2026-11-29", "campaign_id": "a", "spend": "10", "conversions": "2", "clicks": 10},
        {
            "date": "2026-11-30",
            "campaign_id": "a",
            "spend": "20",
            "conversions": None,
            "clicks": 10,
        },
    ]
    dataset = parse_report(json.dumps(rows).encode(), "data.json", "google_ads", "USD")
    facts = evidence(dataset)
    assert facts["current"]["cpa"] is None
    assert facts["current"]["cvr"] is None
    assert facts["current"]["conversions"] is None
    rows[-1]["conversions"] = "2"
    facts = evidence(parse_report(json.dumps(rows).encode(), "data.json", "google_ads", "USD"))
    text, _ = rule_diagnosis("CPA", facts)
    assert "补充" in text


def test_public_case_is_visible_without_becoming_a_campaign_report(workbench_root: Path) -> None:
    app = create_workbench(workbench_root)
    reference = {"id": "public-shop", "platform": "qianchuan", "rows": [["2026-06-13", 0, 211.60]]}
    app.state.store.save(reference, "reference")
    client = TestClient(app)
    state = client.get("/api/state?platform=qianchuan").json()
    assert state["references"] == [reference]
    assert reference["id"] not in {d["id"] for d in state["datasets"]}
    assert client.get("/api/state?platform=google_ads").json()["references"] == []
    assert client.get("/api/datasets/public-shop").status_code == 404


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "1e99"])
def test_invalid_import_is_not_stored(workbench_root: Path, value: str) -> None:
    client = TestClient(create_workbench(workbench_root))
    before = client.get("/api/state").json()["datasets"]
    report = f"date,campaign_id,spend\n2026-11-30,a,{value}\n"
    assert (
        client.post("/api/uploads", files={"file": ("bad.csv", report.encode())}).status_code == 422
    )
    assert client.get("/api/state").json()["datasets"] == before


def test_duplicate_rows_and_cross_origin(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))
    report = "date,campaign_id,spend\n2026-11-30,a,10\n2026-11-30,a,20\n"
    assert (
        client.post("/api/uploads", files={"file": ("bad.csv", report.encode())}).status_code == 422
    )
    assert (
        client.post(
            "/api/chat", headers={"Origin": "https://elsewhere.example"}, json={}
        ).status_code
        == 403
    )
    assert client.get("/api/state", headers={"Host": "elsewhere.example"}).status_code == 403


def test_report_metadata_and_absolute_percentages() -> None:
    rows = [
        {
            "date": "2026-11-22",
            "campaign_id": "a",
            "spend": 10,
            "impressions": 1000,
            "clicks": 100,
            "conversions": 20,
        },
        {
            "date": "2026-11-29",
            "campaign_id": "a",
            "spend": 10,
            "impressions": 1000,
            "clicks": 100,
            "conversions": 10,
        },
        {
            "date": "2026-11-30",
            "campaign_id": "a",
            "spend": 999,
            "impressions": 1000,
            "clicks": 100,
            "conversions": 10,
        },
    ]
    source = {"timezone": "UTC", "data_complete_through": "2026-11-29", "daily": rows}
    dataset = parse_report(json.dumps(source).encode(), "data.json", "google_ads", "USD")
    facts = evidence(dataset)
    assert dataset["timezone"] == "UTC"
    assert facts["current"]["spend"] == "10.000000"
    text, _ = rule_diagnosis("CTR", facts)
    assert "CTR **10.0%**" in text
    assert "转化率为 **10.0%**" in text


def test_shared_agent_reads_only_the_selected_report(
    workbench_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from paid_media_agent.assembly import build_agent_components
    from paid_media_agent.surfaces.workbench import app as workbench
    from paid_media_agent.testing.demo_script import build_demo_model

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")

    def components(**kwargs):
        kwargs["settings"] = kwargs["settings"].model_copy(
            update={"paid_media_model": "scripted:demo"}
        )
        return build_agent_components(**kwargs, model=build_demo_model())

    monkeypatch.setattr(workbench, "build_agent_components", components)
    client = TestClient(create_workbench(workbench_root))
    report = resources.files("paid_media_agent.fixtures.data").joinpath("google_ads.json")
    imported = client.post("/api/uploads", files={"file": ("google.json", report.read_bytes())})
    assert imported.status_code == 200
    result = client.post(
        "/api/chat",
        json={
            "text": "Compare periods",
            "dataset_id": imported.json()["id"],
            "request_id": str(uuid4()),
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["message"]["mode"] == "agent"
    text = result.json()["message"]["text"]
    assert "google_ads" in text and "selected-report" in text
    assert "meta_ads" not in text


def test_qianchuan_daily_scope_and_action(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))
    template = client.get("/api/template.csv?platform=qianchuan").text
    report = (
        template
        + "2026-12-11,p1,计划一,s1,组合装,300,30,,,,2026-12-12\n2026-12-12,p1,计划一,s1,组合装,300,20,,,,2026-12-12\n2026-12-12,p2,计划二,s2,体验装,999,1,,,,2026-12-12\n"
    )
    up = client.post(
        "/api/uploads",
        data={"platform": "qianchuan"},
        files={"file": ("日报.csv", report.encode("utf-8"))},
    )
    assert up.status_code == 200, up.text
    card = up.json()
    assert card["products"] == {"s1": "组合装", "s2": "体验装"} and not card["sample"]
    body = {
        "dataset_id": card["id"],
        "request_id": str(uuid4()),
        "text": "组合装周六比周五贵了吗？",
    }
    result = client.post("/api/chat", json=body)
    assert result.status_code == 200, result.text
    message = result.json()["message"]
    facts = message["evidence"]
    assert facts["current"]["cpa"] == "15.000000" and facts["previous"]["cpa"] == "10.000000"
    assert facts["current_plans"] == ["p1"] and facts["current"]["ctr"] is None
    thread = result.json()["conversation"]["id"]
    follow = client.post(
        "/api/chat",
        json={
            **body,
            "conversation_id": thread,
            "text": "这边只有日报，还需要什么？",
            "request_id": str(uuid4()),
        },
    ).json()["message"]
    assert follow["evidence"] == facts
    saved = client.post(
        "/api/actions",
        json={"conversation_id": thread, "message_id": message["id"], "title": "核对订单"},
    ).json()
    assert saved["product_id"] == "s1" and saved["window"] == facts["window"]
    shop = client.get("/api/state?platform=qianchuan").json()
    assert {d["id"] for d in shop["datasets"]} == {card["id"], "sample-qianchuan"}
    assert [c["id"] for c in shop["conversations"]] == [thread]
    assert [a["id"] for a in shop["actions"]] == [saved["id"]]
    assert (
        saved["baseline"] == facts["current"] and saved["comparison_baseline"] == facts["previous"]
    )
    detail = client.get(
        "/api/datasets/" + card["id"],
        params={"product_id": "s2", "observation_day": "2026-12-12", "baseline_day": "2026-12-11"},
    ).json()["evidence"]
    assert detail["current"]["spend"] == "999.000000" and detail["previous"]["spend"] is None
    assert (
        client.get("/api/datasets/" + card["id"], params={"product_id": "不存在"}).status_code
        == 422
    )


def test_qianchuan_week_request_never_returns_daily_figures(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))
    header = "日期,计划ID,商品ID,商品名称,实际消耗,归因支付订单数,数据完整截止日\n"
    rows = "".join(
        f"2026-12-{day:02},p,s,组合装,30,{orders},2026-12-07\n"
        for day, orders in enumerate([3, 3, 3, 3, 3, 2, 1], start=1)
    )
    upload = client.post(
        "/api/uploads",
        data={"platform": "qianchuan"},
        files={"file": ("模拟七天.csv", (header + rows).encode())},
    )
    assert upload.status_code == 200
    dataset = upload.json()["id"]
    selected = {"product_id": "s", "baseline_day": "2026-12-06", "observation_day": "2026-12-07"}

    def ask(question, **scope):
        return client.post(
            "/api/chat",
            json={"dataset_id": dataset, "request_id": str(uuid4()), "text": question, **scope},
        )

    daily = ask("组合装12月6日和12月7日每单广告费差多少？", **selected)
    assert daily.status_code == 200, daily.text
    reply = daily.json()
    assert "从 15 元变为 30 元" in reply["message"]["text"]
    follow_up = {"conversation_id": reply["conversation"]["id"]}
    for question, scope in [
        ("上周一共花了多少钱？", {}),
        ("组合装上周平均一单多少钱？", selected),
        ("最近 7 天呢？", follow_up),
        ("那一周的趋势呢？", {**selected, **follow_up}),
        ("12月1日至7日组合装平均一单多少钱？", selected),
        ("比较周一到周日的成交情况", selected),
        ("12月1日-12月7日一共多少单？", selected),
        ("看看上个月的总数", selected),
    ]:
        rejected = ask(question, **scope)
        assert rejected.status_code == 422, (question, rejected.text)
        assert set(rejected.json()) == {"detail"}
        assert "只能比较两个北京时间自然日" in rejected.json()["detail"]
    assert (
        len(client.get(f"/api/conversations/{follow_up['conversation_id']}").json()["messages"])
        == 2
    )
    assert ask("对比组合装上周日和周一的订单", **selected).status_code == 200


def test_qianchuan_incomplete_and_unsupported_grain() -> None:
    from paid_media_agent.surfaces.workbench.qianchuan import comparison

    row = {
        "date": "2026-12-11",
        "campaign_id": "p1",
        "product_id": "s1",
        "product_name": "组合装",
        "spend": 100,
        "paid_orders": None,
    }

    def load(rows):
        return parse_report(json.dumps(rows).encode(), "账目.json", "qianchuan", "CNY")

    zero = {**row, "date": "2026-12-12", "paid_orders": 0}
    data = load(
        [
            row,
            zero,
            {**zero, "campaign_id": "p2", "product_id": "", "product_name": "", "spend": 1000},
        ]
    )
    facts = comparison(data, "组合装周五和周六")
    assert facts["unmapped_plans"] and not facts["cutoff_declared"]
    assert (
        facts["previous"]["conversions"] is None and facts["current"]["conversions"] == "0.000000"
    )
    assert facts["previous"]["cpa"] is None and facts["current"]["cpa"] is None
    assert facts["current"]["spend"] == "100.000000"
    for bad in (
        [row, row],
        [row, {**zero, "product_id": "s2"}],
        [{**row, "product_name": ""}],
        [{**row, "paid_orders": 1.1}],
        [{**row, "currency": "USD"}],
    ):
        with pytest.raises(ValueError):
            load(bad)
    with pytest.raises(ValueError, match="归因支付订单数"):
        load([{k: v for k, v in row.items() if k != "paid_orders"} | {"成交数": 5}])
    with pytest.raises(ValueError, match="不唯一"):
        comparison(load([row, zero, {**row, "date": "2026-12-04"}]), "组合装周五与周六")
    with pytest.raises(ValueError, match="请选择"):
        comparison(data, "礼盒怎么样")
    with pytest.raises(ValueError, match="报表截止日"):
        comparison(data, "组合装2026-12-13")


def test_qianchuan_agent_reads_scoped_paid_orders(
    workbench_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain_core.messages import AIMessage

    from paid_media_agent.assembly import build_agent_components
    from paid_media_agent.surfaces.workbench import app as workbench
    from paid_media_agent.testing.scripted_model import (
        ScriptedChatModel,
        last_tool_results,
        tool_call_message,
    )

    seen = []

    def finish(messages):
        result = last_tool_results(messages)[0]
        seen.append(result)
        return AIMessage(content="取数完成")

    def open_wiki(messages):
        system = " ".join(str(m.content) for m in messages if m.type == "system")
        assert "没有专职投手" in system and "/skills/paid-media-wiki/SKILL.md" in system
        return tool_call_message("read_file", {"file_path": "/skills/paid-media-wiki/SKILL.md"})

    def discover_report(messages):
        assert "qianchuan-low-delivery.md" in str(messages[-1].content)
        return tool_call_message("discover_tools", {"query": "get_product_daily_comparison"})

    model = ScriptedChatModel(
        steps=[
            open_wiki,
            discover_report,
            lambda _: tool_call_message(
                "qianchuan__get_product_daily_comparison", {"account_alias": "selected-report"}
            ),
            finish,
        ]
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")

    def components(**kwargs):
        kwargs["settings"] = kwargs["settings"].model_copy(
            update={"paid_media_model": "scripted:demo"}
        )
        return build_agent_components(**kwargs, model=model)

    monkeypatch.setattr(workbench, "build_agent_components", components)
    client = TestClient(create_workbench(workbench_root))
    result = client.post(
        "/api/chat",
        json={
            "dataset_id": "sample-qianchuan",
            "request_id": str(uuid4()),
            "text": "组合装周五对比周六",
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["message"]["mode"] == "agent"
    assert seen[0]["kind"] == "read_result", seen
    assert seen[0]["preview"]["previous"]["cpa"] == "10.000000"
    assert seen[0]["preview"]["current"]["cpa"] == "15.000000"


def test_shop_first_screen_and_checked_costs(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))

    def ask(text, **extra):
        r = client.post(
            "/api/chat",
            json={
                "text": text,
                "dataset_id": "sample-qianchuan",
                "request_id": str(uuid4()),
                **extra,
            },
        )
        assert r.status_code == 200, r.text
        return r.json()

    result = ask("最近 CPA 为什么上涨？请核对统计口径并给出排查顺序。")
    msg = result["message"]
    view = msg["merchant"]
    assert "从 10 元变为 15 元" in view["headline"] and "订单掉得更快" in view["headline"]
    assert view["headline"].startswith("广告花得少了")
    amount = ask("组合装每单广告费贵了多少？")["message"]["merchant"]
    assert "多花 5 元" in amount["headline"].split("。")[0]
    assert view["rows"] == [
        ["广告花费", "700 元", "480 元", "减少31.4%"],
        ["广告记下的支付订单", "70 单", "32 单", "减少54.3%"],
        ["平均每单广告费", "10 元", "15 元", "增加50%"],
    ]
    assert "体验装" in view["next_step"] and "28 单" in view["next_step"]
    assert msg["action_title"] == view["next_step"]
    assert msg["sample"] is True
    assert any("只比较两天" in note for note in view["details"])
    econ = ask("组合装还能继续投吗？")["message"]["merchant"]
    assert "还剩 3 元" in econ["headline"] and "差 1 元" in econ["headline"]
    assert ask("组合装还能不能投？")["message"]["merchant"]["headline"] == econ["headline"]
    assert any("最多可花 14 元" in item for item in econ["details"])
    card = workbench_root / "workspace/skills/company-context/SKILL.md"
    card.write_text(card.read_text().replace("减：实际货品成本", "未知成本"))
    without_card = ask("组合装还能继续投吗？")["message"]["merchant"]
    assert "判断不了" in without_card["headline"]
    # An older saved diagnosis gains a presentation without rewriting its original text.
    store = client.app.state.store
    thread = store.get(result["conversation"]["id"], "conversation")
    historic = thread["messages"][-1]
    historic.pop("merchant")
    historic["text"] = "旧版核查记录"
    store.save(thread, "conversation")
    displayed = client.get("/api/conversations/" + thread["id"]).json()["messages"][-1]
    assert displayed["historic"] and displayed["merchant"]["rows"] == view["rows"]
    assert "merchant" not in store.get(thread["id"], "conversation")["messages"][-1]


def test_shop_missing_zero_and_model_followup() -> None:
    from paid_media_agent.surfaces.workbench.merchant import incorporate_model, merchant_answer
    from paid_media_agent.surfaces.workbench.qianchuan import comparison

    rows = [
        {
            "date": "2026-12-11",
            "campaign_id": "p",
            "product_id": "x",
            "product_name": "组合装",
            "paid_orders": None,
            "spend": 36,
        },
        {
            "date": "2026-12-12",
            "campaign_id": "p",
            "product_id": "x",
            "product_name": "组合装",
            "paid_orders": 0,
            "spend": 36,
        },
    ]
    data = parse_report(json.dumps(rows).encode(), "数据.json", "qianchuan", "CNY")
    facts = comparison(data, "组合装周五和周六")
    view = merchant_answer(facts, "一单为什么贵了？")
    assert "没有填写支付单数" in view["headline"] and "0 个支付订单" in view["headline"]
    assert "当天订单可能还没记全" in view["headline"]
    assert view["rows"][1][1:3] == ["未提供", "0 单"] and view["rows"][2][1:3] == [
        "算不出",
        "算不出",
    ]
    context = merchant_answer(facts, "组合装没参加活动，券晚上才生效。")
    invalid = json.dumps({"headline": "cutoff_declared=True", "next_step": "看订单"})
    assert incorporate_model(context, invalid) == context
    for prefix in ("已核实", "结论先行"):
        preamble = json.dumps(
            {"headline": prefix + "，组合装没有报名。", "next_step": "核对券生效时间。"}
        )
        assert incorporate_model(context, preamble) == context
    assert "当天参加活动了吗" not in context["next_step"]
    model_reply = json.dumps(
        {"headline": "已知道组合装没有报名。", "next_step": "能看看券生效前的花费吗？"}
    )
    follow = incorporate_model(context, model_reply)
    assert follow["headline"].startswith("已知道") and "没记全" in follow["headline"]
    assert follow["next_step"] == "能看看券生效前的花费吗？"


def test_shop_return_and_orders_through_chat(workbench_root: Path) -> None:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from paid_media_agent.surfaces.workbench.merchant import incorporate_model

    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    yesterday = today - timedelta(days=1)
    client = TestClient(create_workbench(workbench_root))
    data = {
        "platform": "qianchuan",
        "currency": "CNY",
        "data_complete_through": str(today),
        "daily": [
            {
                "date": str(day),
                "campaign_id": pid,
                "product_id": pid,
                "product_name": name,
                "spend": spend,
                "paid_gmv": gmv,
                "paid_orders": qty,
            }
            for day, pid, name, spend, gmv, qty in [
                (yesterday, "c", "组合装", 200, 798, 20),
                (today, "c", "组合装", 300, 798, 20),
                (yesterday, "t", "体验装", 100, 150, 15),
                (today, "t", "体验装", 100, 0, 0),
            ]
        ],
    }
    card = client.post(
        "/api/uploads",
        data={"platform": "qianchuan"},
        files={"file": ("日报.json", json.dumps(data).encode())},
    ).json()

    def ask(question, **scope):
        return client.post(
            "/api/chat",
            json={"dataset_id": card["id"], "request_id": str(uuid4()), "text": question, **scope},
        )

    question = (
        "你给我看一下，我今天的数据对比昨天的有什么变化呢？我的Roy怎么样了？我明天该如何投放呢"
    )
    resp = ask(question)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    view = body["message"]["merchant"]
    assert view["topic"] == "roas" and "全部计划" in view["headline"]
    assert view["rows"][0][1:3] == ["300 元", "400 元"]
    assert view["rows"][1][1:3] == ["948 元", "798 元"]
    assert view["rows"][2][1:3] == ["3.16 元", "2 元"]  # 798 / 400 rounds to 2
    assert view["rows"][2][-1] == "减少36.9%"  # computed before display rounding
    assert body["message"]["evidence"]["window"]["start"] == str(today)
    assert "3.16 元" in view["headline"] and "预算" in view["next_step"]
    assert (
        incorporate_model(view, '{"headline":"现在可以加一倍预算","next_step":"立刻执行"}') == view
    )

    by_item = ask("组合装每花一元广告费对应多少支付金额？").json()["message"]["merchant"]
    assert "3.99 元" in by_item["headline"] and "2.66 元" in by_item["headline"]
    zero = ask("体验装ROI").json()["message"]["merchant"]
    assert zero["rows"][2][2] == "0 元"
    orders = ask("今天的订单比昨天多了吗？").json()["message"]["merchant"]
    assert orders["topic"] == "orders" and orders["rows"][0][1:3] == ["35 单", "20 单"]
    assert "35 单" in orders["headline"] and "20 单" in orders["headline"]
    assert ask("礼盒的ROI怎么样？", conversation_id=body["conversation"]["id"]).status_code == 422
    assert ask("组合装的净成交ROI怎么样？").json()["message"]["merchant"]["topic"] == "net_return"

    # Format older replies against their original evidence without updating stored messages.
    store = client.app.state.store
    old = store.get(body["conversation"]["id"], "conversation")
    old["messages"][-1]["merchant"]["topic"] = "daily"
    old["messages"][-1]["text"] = "当时回答了每单成本。"
    store.save(old, "conversation")
    presented = client.get("/api/conversations/" + old["id"]).json()["messages"][-1]
    assert presented["historic"] and presented["merchant"]["headline"] == view["headline"]
    assert store.get(old["id"], "conversation")["messages"][-1]["text"] == "当时回答了每单成本。"


def test_small_shop_triage_follows_the_merchants_clarification(workbench_root: Path) -> None:
    client = TestClient(create_workbench(workbench_root))

    def ask(text, thread=None):
        return client.post(
            "/api/chat",
            json={
                "dataset_id": "sample-qianchuan",
                "text": text,
                "request_id": str(uuid4()),
                "conversation_id": thread,
            },
        )

    start = ask("没量了")
    assert start.status_code == 200, start.text
    thread = start.json()["conversation"]["id"]
    triage = start.json()["message"]["merchant"]
    assert triage["topic"] == "volume" and triage["next_step"].count("？") == 1
    assert triage["rows"][1][0] == "广告展示次数" and "每单" not in triage["headline"]
    spend = ask("组合装的钱花不出去", thread).json()["message"]["merchant"]
    assert spend["topic"] == "spend" and "300 元" in spend["headline"]
    shows = ask("展示少了", thread).json()["message"]
    assert shows["evidence"]["product_name"] == "组合装"
    assert (
        shows["merchant"]["topic"] == "impressions"
        and "还没有数据" in shows["merchant"]["headline"]
    )
    orders = ask("钱照花却少卖了", thread).json()["message"]["merchant"]
    assert orders["topic"] == "orders" and "20 单" in orders["headline"]
    assert ask("没有这款的礼盒曝光少了", thread).status_code == 422
    assert ask("值不值？").json()["message"]["merchant"]["topic"] == "worth"
    order_value = ask("组合装下单ROI至少2，这样就能保本吗？").json()["message"]
    assert (
        order_value["merchant"]["topic"] == "order_return" and "单凭下单投产" in order_value["text"]
    )
    assert "goal" not in order_value["evidence"]
    assert ask("组合装每单贵了多少？").json()["message"]["merchant"]["topic"] == "daily"


def test_shop_return_handles_partial_missing_and_zero_spend() -> None:
    from datetime import date

    from paid_media_agent.surfaces.workbench.merchant import merchant_answer
    from paid_media_agent.surfaces.workbench.qianchuan import ALL_PLANS, comparison

    raw = {
        "platform": "qianchuan",
        "data_complete_through": "2026-12-12",
        "daily": [
            {
                "date": "2026-12-10",
                "campaign_id": "p",
                "spend": 50,
                "paid_gmv": 100,
                "paid_orders": None,
            },
            {
                "date": "2026-12-11",
                "campaign_id": "p",
                "spend": 60,
                "paid_gmv": 120,
                "paid_orders": 3,
            },
            {
                "date": "2026-12-11",
                "campaign_id": "q",
                "spend": 40,
                "paid_gmv": None,
                "paid_orders": 2,
            },
            {"date": "2026-12-12", "campaign_id": "p", "spend": 0, "paid_gmv": 5, "paid_orders": 1},
        ],
    }
    data = parse_report(json.dumps(raw).encode(), "日报.json", "qianchuan", "CNY")

    def ask(before, after):
        q = "投产如何？"
        facts = comparison(
            data, q, ALL_PLANS, date.fromisoformat(after), date.fromisoformat(before)
        )
        return merchant_answer(facts, q)

    view = ask("2026-12-10", "2026-12-11")
    assert view["rows"][2][1:3] == ["2 元", "算不出"]
    assert "2 元" in view["headline"] and "缺广告对应的支付金额" in view["headline"]
    assert "计划不同" in view["headline"]
    zero_spend = ask("2026-12-11", "2026-12-12")
    assert "花费是 0 元" in zero_spend["headline"] and zero_spend["rows"][2][2] == "算不出"
    missing = ask("2026-12-13", "2026-12-14")
    assert "超过报表截止日" in missing["headline"] and "支付投产" in missing["headline"]
    assert "广告花费" in missing["next_step"] and "支付金额" in missing["next_step"]
    assert all(row[1:3] == ["未提供", "未提供"] for row in missing["rows"])


def test_goal_planning_and_later_review(workbench_root: Path) -> None:
    from paid_media_agent.surfaces.workbench.merchant import incorporate_model

    client = TestClient(create_workbench(workbench_root))

    def upload(rows, *, simulated=True, cutoff="2026-12-05"):
        data = {
            "platform": "qianchuan",
            "currency": "CNY",
            "sample": simulated,
            "daily": [
                {
                    "date": day,
                    "campaign_id": plan,
                    "product_id": "s1",
                    "product_name": "组合装",
                    "spend": spend,
                    "paid_gmv": paid,
                    "paid_orders": 20,
                    "impressions": 2000,
                    "clicks": 400,
                }
                for day, plan, spend, paid in rows
            ],
        }
        if cutoff:
            data["data_complete_through"] = cutoff
        resp = client.post(
            "/api/uploads",
            data={"platform": "qianchuan"},
            files={"file": ("模拟日报.json", json.dumps(data).encode())},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["id"]

    first = upload(
        [("2026-12-01", "p1", 200, 798), ("2026-12-02", "p1", 300, 798)], cutoff="2026-12-02"
    )

    def ask(question, thread=None):
        resp = client.post(
            "/api/chat",
            json={
                "dataset_id": first,
                "conversation_id": thread,
                "text": question,
                "request_id": str(uuid4()),
            },
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["message"], resp.json()["conversation"]["id"]

    guard, tid = ask("组合装投产至少3，明天能加预算吗？")
    reply = guard["merchant"]
    assert (
        reply["topic"] == "planning"
        and "2.66" in reply["headline"]
        and "先别追加预算" in reply["headline"]
    )
    assert "0.5 元" in reply["next_step"] and "0.75 元" in reply["next_step"]
    assert incorporate_model(reply, '{"next_step":"把出价加倍"}') == reply
    both, _ = ask("我愿意拿100元试新素材", tid)
    assert both["evidence"]["goal"] == {"floor": "3", "cap": "100", "trial": True}
    assert "先别追加预算" in both["text"]
    metric, _ = ask("组合装的退款后净投产是多少？", tid)
    assert metric["merchant"]["topic"] == "net_return"
    trial, other = ask("组合装，我愿意拿100元试新素材")
    assert trial["evidence"]["goal"] == {"cap": "100", "trial": True}
    assert "100 元" in trial["merchant"]["next_step"] and "作对照" in trial["merchant"]["next_step"]
    assert "floor" not in trial["evidence"]["goal"]
    pending, pending_thread = ask("组合装我想多卖，能加预算吗？")
    assert "至少希望卖回" in pending["merchant"]["next_step"]
    answered, _ = ask("2.5", pending_thread)
    assert "达到了你要求的 2.5" in answered["text"]
    hist = client.get("/api/conversations/" + tid).json()["messages"]
    assert next(m for m in hist if m["id"] == guard["id"])["merchant"] == reply
    saved_input = {"conversation_id": tid, "message_id": both["id"], "title": "先检查涨价的素材"}
    saved = client.post("/api/actions", json=saved_input).json()
    assert saved["goal"] == both["evidence"]["goal"] and saved["baseline_plans"] == ["p1"]
    path = "/api/actions/" + saved["id"] + "/review"
    later = [("2026-12-05", "p1", 200, 700)]
    method = {
        "dataset_id": upload(later),
        "implemented_on": "2026-12-03",
        "observed_on": "2026-12-05",
        "same_shop": True,
        "trial_spend": "100",
    }
    for override in (
        {"same_shop": False},
        {"implemented_on": "2026-12-05"},
        {"dataset_id": upload(later, simulated=False)},
        {"dataset_id": upload(later, cutoff=None)},
        {"dataset_id": upload([("2026-12-05", "p2", 200, 700)])},
    ):
        assert client.post(path, json={**method, **override}).status_code == 422
    result = client.post(path, json=method)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "in_progress"
    summary = " ".join(result.json()["review"]["notes"])
    assert "2.66" in summary and "3.5" in summary and "达到当时定的投产底线 3" in summary
    assert "已到上限 100 元" in summary and "还不能确定" in summary
    saved_again = client.post("/api/actions", json=saved_input).json()
    assert saved_again["review"] == result.json()["review"]
    assert (
        client.patch("/api/actions/" + saved["id"], json={"status": "completed"}).json()["review"]
        == saved_again["review"]
    )
    missing = {
        **method,
        "dataset_id": upload([("2026-12-05", "p1", 200, None)]),
        "trial_spend": None,
    }
    newest = client.post(path, json=missing).json()["review"]
    assert "算不出支付投产" in newest["notes"][0]
    assert not any("达到当时" in note for note in newest["notes"])
    assert client.get("/api/state").json()["actions"][0]["review"] == newest
    assert client.get("/api/state").json()["actions"][0]["status"] == "completed"

    # A target set for one product never becomes a new product's target.
    sample = "sample-qianchuan"

    def on_sample(text, thread=None):
        return client.post(
            "/api/chat",
            json={
                "dataset_id": sample,
                "conversation_id": thread,
                "text": text,
                "request_id": str(uuid4()),
            },
        )

    scoped = on_sample("组合装投产至少 3.5").json()
    assert "暂时算不出" in scoped["message"]["text"]
    scoped_thread = scoped["conversation"]["id"]
    switched = on_sample("体验装投产怎么样？", scoped_thread).json()["message"]
    assert "goal" not in switched["evidence"]
    assert on_sample("体验装投产至少3，组合装最多100元试新素材").status_code == 422
    assert on_sample("礼盒投产至少3", scoped_thread).status_code == 422


@pytest.mark.parametrize(
    ("text", "previous", "expected"),
    [
        ("投产底线是三点五", {}, {"floor": "3.5"}),
        ("投产至少3到4", {}, {"pending": "floor"}),
        ("如果组合装投产至少3", {}, {"pending": "floor"}),
        ("组合装最多100美元试新素材", {}, {"trial": True, "pending": "cap"}),
        ("每天最多100元试新素材", {}, {"trial": True, "pending": "cap"}),
        ("100倍", {"trial": True, "pending": "cap"}, {"trial": True, "pending": "cap"}),
        ("这次愿意拿零元测试素材", {"pending": "floor"}, {"trial": True, "cap": "0"}),
        ("这轮素材测试预算是100元", {}, {"trial": True, "cap": "100"}),
        ("取消投放目标", {"trial": True, "cap": "100", "floor": "3"}, {}),
    ],
)
def test_merchant_stated_constraints(text, previous, expected) -> None:
    from paid_media_agent.surfaces.workbench.planning import planning_goal

    assert planning_goal(text, previous)[0] == expected
