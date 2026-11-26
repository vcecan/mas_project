import json

import pytest

from mas_project.dataset import DEFAULT_PATH, load_documents, split_into_chunks


def test_chunks_respect_limit_and_lose_nothing():
    text = ("line é\n" * 5000) + ("é" * 3000)  # a non-ASCII char, and one long line with no break at all
    chunks = split_into_chunks(text, max_kb=1)
    assert all(len(c.encode("utf-8")) <= 1024 for c in chunks)
    assert "".join(chunks) == text


def test_load_documents_roundtrip(tmp_path):
    path = tmp_path / "docs.jsonl"
    rows = [{"id": 0, "title": "A", "part": 1, "text": "hello"}, {"id": 1, "title": "A", "part": 2, "text": "wörld"}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    docs = load_documents(path)
    assert [(d.title, d.part, d.text) for d in docs] == [("A", 1, "hello"), ("A", 2, "wörld")]


def test_missing_file_says_how_to_fix(tmp_path):
    with pytest.raises(FileNotFoundError, match="mas_project.dataset"):
        load_documents(tmp_path / "nope.jsonl")


def test_real_chunks_within_limit():
    assert all(d.size_kb <= 800 for d in load_documents(DEFAULT_PATH))