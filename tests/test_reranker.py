from types import SimpleNamespace

from backend import reranker
from backend.reranker import is_junk_chunk, rerank


def doc(text):
    return SimpleNamespace(page_content=text)


class FakeClient:
    def __init__(self, order, scores=None):
        self.order = order
        self.scores = scores or [1.0] * len(order)
        self.calls = []

    def rerank(self, **kw):
        self.calls.append(kw)
        pairs = list(zip(self.order, self.scores))[: kw["top_n"]]
        return SimpleNamespace(
            results=[SimpleNamespace(index=i, relevance_score=sc) for i, sc in pairs]
        )


class BrokenClient:
    def rerank(self, **kw):
        raise RuntimeError("boom")


DOCS = [doc("a"), doc("b"), doc("c"), doc("d")]


def test_rerank_orders_by_client():
    client = FakeClient([2, 0, 3, 1])
    out = rerank("q", DOCS, top_n=2, client=client)
    assert [d.page_content for d in out] == ["c", "a"]
    assert client.calls[0]["documents"] == ["a", "b", "c", "d"]
    assert client.calls[0]["top_n"] == 2


def test_rerank_falls_back_on_error():
    out = rerank("q", DOCS, top_n=2, client=BrokenClient())
    assert [d.page_content for d in out] == ["a", "b"]


def test_rerank_empty_and_single():
    assert rerank("q", [], client=FakeClient([])) == []
    assert rerank("q", [DOCS[0]], client=BrokenClient()) == [DOCS[0]]


def test_top_n_capped_to_len():
    out = rerank("q", DOCS, top_n=99, client=FakeClient([0, 1, 2, 3]))
    assert len(out) == 4


def test_junk_filter():
    refs = "[31] AIMultiple. (2026). Use Cases. https://x.com\n[32] ByteIota. (2026). Stars. https://y.com"
    assert is_junk_chunk(refs)
    assert not is_junk_chunk("Moltbot natively supports 9+ messaging platforms simultaneously.")


def test_enabled_flag(monkeypatch):
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    assert not reranker.reranker_enabled()
    monkeypatch.setenv("COHERE_API_KEY", "x")
    assert reranker.reranker_enabled()
    monkeypatch.setenv("USE_RERANKER", "false")
    assert not reranker.reranker_enabled()


def test_min_score_drops_weak_chunks():
    client = FakeClient([2, 0, 3, 1], scores=[0.9, 0.6, 0.05, 0.01])
    out = rerank("q", DOCS, top_n=4, client=client, min_score=0.3)
    assert [d.page_content for d in out] == ["c", "a"]


def test_min_keep_floor():
    client = FakeClient([2, 0, 3, 1], scores=[0.2, 0.1, 0.05, 0.01])
    out = rerank("q", DOCS, top_n=4, client=client, min_score=0.5, min_keep=2)
    assert [d.page_content for d in out] == ["c", "a"]


def test_min_score_from_env(monkeypatch):
    monkeypatch.setenv("RERANK_MIN_SCORE", "0.5")
    client = FakeClient([1, 0, 2, 3], scores=[0.9, 0.8, 0.7, 0.1])
    out = rerank("q", DOCS, top_n=4, client=client, min_keep=1)
    assert len(out) == 3


def test_score_log_written(monkeypatch, tmp_path):
    import json

    log = tmp_path / "scores.jsonl"
    monkeypatch.setenv("RERANK_LOG_FILE", str(log))
    client = FakeClient([1, 0, 2, 3], scores=[0.9, 0.4, 0.2, 0.05])
    rerank("my question", DOCS, top_n=4, client=client, min_score=0.3, min_keep=1)
    rec = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert rec["query"] == "my question"
    assert [r["kept"] for r in rec["results"]] == [True, True, False, False]
    assert rec["results"][0]["score"] == 0.9


def test_relative_cutoff_narrow_question():
    # one strong chunk, rest weak -> only the strong one plus min_keep floor
    client = FakeClient([0, 1, 2, 3], scores=[0.6, 0.25, 0.2, 0.1])
    out = rerank("q", DOCS, top_n=4, client=client, min_ratio=0.5, min_keep=1)
    assert [d.page_content for d in out] == ["a"]


def test_relative_cutoff_broad_question_keeps_all():
    client = FakeClient([0, 1, 2, 3], scores=[0.8, 0.75, 0.7, 0.65])
    out = rerank("q", DOCS, top_n=4, client=client, min_ratio=0.5, min_keep=1)
    assert len(out) == 4


def test_relative_cutoff_min_keep_floor():
    client = FakeClient([0, 1, 2, 3], scores=[0.6, 0.25, 0.2, 0.1])
    out = rerank("q", DOCS, top_n=4, client=client, min_ratio=0.5, min_keep=2)
    assert [d.page_content for d in out] == ["a", "b"]
