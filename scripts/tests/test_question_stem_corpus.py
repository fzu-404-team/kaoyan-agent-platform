"""Validate the SQL projection and the immutable stem-only corpus release."""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "build-question-stem-corpus.py"
build_release = runpy.run_path(str(SCRIPT))["build_release"]


def test_readonly_projection_and_release(tmp_path: Path) -> None:
    """Only the allowlisted columns reach the replica, even with a noisy fake."""
    db = Mock()
    db.rows.return_value = [{
        "id": 31, "version": 4, "subject": "数据结构", "knowledge_point": "栈",
        "difficulty": "MEDIUM", "source_type": "COURSE_EXERCISE",
        "content": "下面哪项描述了栈？", "option_a": "甲", "option_b": "乙",
        "option_c": "丙", "option_d": "丁", "answer": "secret-answer", "analysis": "secret-analysis",
        "user_id": 999, "userAnswer": "secret-user-answer",
    }]
    base = tmp_path / "base.json"
    original = [{"id": "existing", "domain": "knowledge"}]
    base.write_text(json.dumps(original), encoding="utf-8")
    release = build_release(db, base, tmp_path / "releases", date(2026, 12, 2))
    db.rows.assert_called_once()
    statement = db.rows.call_args.args[0]
    assert statement.startswith("SELECT JSON_OBJECT(")
    assert statement.count(";") == 1
    assert "WHERE review_status='APPROVED' AND active=1" in statement
    assert not re.search(r"answer|analysis|user", statement, re.I)
    assert re.findall(r"`(\w+)`", statement) == [
        "id", "version", "subject", "knowledge_point", "difficulty", "source_type",
        "content", "option_a", "option_b", "option_c", "option_d",
    ]
    target = Path(release["file"])
    content = target.read_text(encoding="utf-8")
    records = json.loads(content)
    assert records[:-1] == json.loads(base.read_text(encoding="utf-8")) == original
    record = records[-1]
    assert record["id"] == "question-" + sha256(b"31:4").hexdigest()[:12]
    assert (record["domain"], record["url"], record["reviewStatus"]) == ("question", "", "verified")
    assert record["content"] == "下面哪项描述了栈？\nA. 甲\nB. 乙\nC. 丙\nD. 丁"
    assert record["metadata"] == {
        "kind": "question_stem", "questionId": 31, "version": 4, "subject": "数据结构",
        "knowledgePoint": "栈", "difficulty": "MEDIUM", "sourceType": "COURSE_EXERCISE",
    }
    assert "secret" not in content and "user_id" not in content
    assert release["questionRecords"] == 1 and release["total"] == 2
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert release["releaseId"] == "rag-v1-" + sha256(canonical.encode()).hexdigest()[:16]
    assert build_release(db, base, target.parent, date(2026, 12, 2)) == release
    target.write_text("existing file", encoding="utf-8")
    with pytest.raises(ValueError, match="同名版本"):
        build_release(db, base, target.parent, date(2026, 12, 2))
    assert target.read_text(encoding="utf-8") == "existing file"
