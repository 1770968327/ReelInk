"""Mobile documents are content, never desktop jobs or media references."""

import pytest

from backend.phone_notes import normalize


def test_notes_are_reidentified_and_relinked():
    raw = {
        "id": "from-a-different-knowledge-base",
        "title": "原文校对",
        "summary": "从安卓发送的测试笔记",
        "memo": "独立备注",
        "path": "ignored",
        "profile": "ignored",
        "status": "running",
        "frames": [{"file": "ignore.jpg", "caption": "山坡", "start": 2.5}],
        "chat": [{"role": "assistant", "content": "山坡", "citations": [{"id": "a", "start": 2.5}]}],
        "favorite": True,
        "segments": [{"start": 2, "end": 4, "text": "看到山坡。"}],
    }
    a, content = normalize(raw)
    b, _ = normalize(raw)
    assert len(a["id"]) == 32 and a["id"] != b["id"] and a["id"] != raw["id"]
    assert a["path"] == a["options"]["profile"] == a["sourceUrl"] == ""
    assert not a["playable"] and a["status"] == "completed" and a["favorite"]
    assert content["chat"][0]["citations"] == [{"id": a["id"], "start": 2.5}]
    assert content["frames"] == [{"file": "", "caption": "山坡", "start": 2.5}]
    assert content["summary"] == raw["summary"] and content["memo"] == raw["memo"]
    assert content["segments"] == raw["segments"]


@pytest.mark.parametrize(
    "bad",
    [
        {"title": " "},
        {"summary": ""},
        {"memo": 10},
        {"memo": "x" * 50001},
        {"tags": [False]},
        {"duration": float("nan")},
        {"duration": -1},
        {"duration": True},
        {"frames": [{"caption": "x", "start": -1}]},
        {"segments": [{"text": "x", "start": 5, "end": 4}]},
        {"chapters": [None]},
        {"points": "wrong"},
        {"chat": [{"content": "x", "citations": ["private"]}]},
        {"mindmap": [{"title": "t", "children": [{}]}]},
    ],
)
def test_reject_malformed_content(bad):
    with pytest.raises(ValueError):
        normalize({"title": "测试", "summary": "测试摘要", **bad})
