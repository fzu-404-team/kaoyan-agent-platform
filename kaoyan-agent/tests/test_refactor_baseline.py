"""Compare frozen legacy outputs and exact logical model requests after migration."""

import copy
import json
from pathlib import Path

import pytest

from prompts import get
from tests.refactor_cases import execute

CASES = json.loads(
    (Path(__file__).parent / "fixtures/helloagents-baseline.json").read_text()
)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", CASES, ids=lambda value: value["case"]["name"])
async def test_frozen_legacy_behavior(case: dict) -> None:
    actual = await execute(case["case"])
    # P0 adds provenance to model-visible sources. The historical fixtures stay
    # unchanged; compare their original logical fields and full public results.
    for call in actual["calls"]:
        for key in ("references", "sources"):
            if key in call["payload"]:
                for row in call["payload"][key]:
                    assert row.get("version") and row.get("locator")
                call["payload"][key] = [{"id": row["id"], "content": row["content"]} for row in call["payload"][key]]
        # 2026-11-03: the profile carries an optional degreeType; legacy cases leave it unset.
        if isinstance(call["payload"].get("profile"), dict) and call["payload"]["profile"]:
            assert call["payload"]["profile"].pop("degreeType") is None
        # 2026-11-19: candidates carry an additive evidenceLevel; legacy ones are all official.
        for row in call["payload"].get("candidates", []) if isinstance(call["payload"], dict) else []:
            assert row.pop("evidenceLevel") == "OFFICIAL_VERIFIED"
    for row in actual["result"].get("candidates", []):
        assert row.pop("evidenceLevel") == "OFFICIAL_VERIFIED"
    if "profileSnapshot" in actual["result"]:
        assert actual["result"]["profileSnapshot"].pop("degreeType") is None
    expected = copy.deepcopy(case["expected"])
    if case["case"]["name"] in {"schools_[]", "schools_['江苏']", "schools_ai"}:
        size = len(expected["result"]["candidates"])
        expected["result"]["answer"] = f"2027 年目录候选 {size} 所。"
    if expected["result"]["resolvedTaskType"] == "KNOWLEDGE_QA":
        knowledge = expected["result"]
        knowledge["answer"] = knowledge["answer"].removeprefix("以下为来源摘要：\n")
        for reference in knowledge["references"]:
            reference["title"] = "【作者原版教材 · 已核对出处】" + reference["title"]
        if case["case"]["name"] == "qa_failure":
            knowledge["notice"] = "AI 解释暂不可用，已保留一条相关资料要点。"
        if case["case"]["name"] == "qa_no_data":
            knowledge["answer"] = "当前资料不足以回答这个问题。"
    # Keep the historical fixture and compare the new actionable clarification.
    if case["case"]["name"] == "schools_missing":
        missing = [
            "请说明报考年份（例如2027年），也可在个人档案中填写。",
            "请说明目标专业名称或六位专业代码。",
            "请在个人档案选择学硕或专硕（也可在本轮说明）",
        ]
        expected["result"].update(
            followUp=missing, answer="推荐条件尚不完整。\n\n" + "\n".join(f"- {item}" for item in missing),
        )
    # 2026-11-02: unsupported admission prose no longer replaces the rule
    # explanation. The frozen fixture keeps the historical AI result.
    if case["case"]["name"] == "schools_ai":
        expected["result"].update(
            explanationMode="fallback",
            notice="AI解释未能与招生资料原文充分对齐，已保留规则候选说明。",
        )
    # 2026-11-02: downgraded results name a fixed fallbackReason.
    reasons = {"qa_failure": "UNAVAILABLE", "schools_ai": "EVIDENCE_MISMATCH"}
    if case["case"]["name"] in reasons:
        expected["result"]["fallbackReason"] = reasons[case["case"]["name"]]
    # 2026-11-02: the practice summary prompt now asks for only the summary field.
    if case["case"]["name"] == "summary_True":
        expected["calls"][0]["instruction"] = get("practice_summary")
    # 2026-11-19: the note prompt uses the server's small-sample judgment.
    if case["case"]["name"] == "document_ai":
        expected["calls"][0]["instruction"] = get("note_expert_0")
    # Trust repair keeps historical fixtures intact, but rejects their legacy
    # free-form learning answer and exposes code-authored wrong-attempt facts.
    for call in expected["calls"]:
        if call["schema"] == "Answer":
            call["instruction"] = get("zhishi_wenda")
    # A general review with interval totals alone cannot locate a weak knowledge point.
    if case["case"]["name"] in {"learning_False", "learning_True"}:
        expected["calls"] = []
        expected["result"]["answer"] = "现有记录还不足以定位具体薄弱点。先回看近期错题，按出错步骤归类，再挑一个最常出错的知识点复练。"
        expected["result"]["explanationMode"] = "rules"
        expected["result"].pop("notice", None)
        if case["case"]["name"] == "learning_False":
            expected["result"]["notice"] = "外部模型未在服务端启用，本项使用本地规则。"
    # 2026-11-02: clarification examples follow the scenario instead of one fixed TCP question.
    if case["case"]["name"] == "clarification":
        expected["result"]["answer"] = ("请说明你指的是哪个知识点或哪份文档。\n"
                                        "推荐问法：请把指代换成具体内容，例如：TCP 拥塞控制中的慢开始是什么意思？")
    if case["case"]["name"] == "document_missing":
        expected["result"]["answer"] = ("请先选择要修改的个人笔记。\n"
                                        "推荐问法：在笔记页选中要修改的笔记后发送：在这份笔记中补充 TCP 拥塞控制的例子。")
    # 2026-11-02: an empty school result names the exam year and the exclusion reasons.
    if case["case"]["name"] == "schools_['广东']":
        expected["result"]["answer"] = ("2027年资料共6个项目，均未满足当前条件。排除原因：地区不匹配6个、专业不匹配3个、"
                                        "学位类型不匹配3个（同一项目可有多项原因）；当前条件为专业081200、学硕，未替换为往年数据。")
    assert actual == expected
