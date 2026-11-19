import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ['AGENT_INTERNAL_KEY'] = 'test-only-internal-key-123456'
os.environ['LLM_API_KEY'] = ''
os.environ['LLM_ENABLED'] = 'false'
os.environ['RAG_BACKEND'] = 'lexical'
os.environ['RAG_DATA'] = str(Path(__file__).resolve().parents[1] / 'knowledge/corpus.json')


@pytest.fixture
def legacy_sample_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the formal small-sample threshold 5 for regression cases written against it.

    2026-11-19 lowered exam_priority.SMALL_SAMPLE to 1 for classroom demos. At 1 the
    small-sample branches only trigger at 0 attempts, so these cases keep covering the
    merge/candidate/validation logic at 5; test_sample_threshold.py covers the current value.
    """
    import exam_priority

    monkeypatch.setattr(exam_priority, "SMALL_SAMPLE", 5)
