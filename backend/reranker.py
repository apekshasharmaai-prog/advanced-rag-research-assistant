"""Retrieve-wide-then-rerank helpers (Cohere Rerank).

The vector search fetches many candidates (good recall); the reranker keeps only the
chunks that best answer the question (good relevancy). If Cohere is not configured or the
call fails, we fall back to the plain vector-search order, so retrieval never breaks.
"""
from __future__ import annotations

import json
import logging
import os
import re

try:  # optional: CI runs the unit tests with only pytest installed
    from dotenv import load_dotenv

    load_dotenv()  # so RERANK_* / COHERE_* values in .env apply even if this imports first
except ImportError:
    pass

logger = logging.getLogger(__name__)

RETRIEVAL_CANDIDATES = int(os.getenv("RETRIEVAL_CANDIDATES", "12"))
RERANK_TOP_N = int(os.getenv("RERANK_TOP_N", "5"))
COHERE_RERANK_MODEL = os.getenv("COHERE_RERANK_MODEL", "rerank-v3.5")

_CITATION_LINE_RE = re.compile(r"^\s*\[\d{1,3}\]\s", re.MULTILINE)
_URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)

_client = None


def reranker_enabled() -> bool:
    """On when a Cohere key is present, unless USE_RERANKER=false."""
    if os.getenv("USE_RERANKER", "true").lower() in ("0", "false", "no"):
        return False
    return bool(os.getenv("COHERE_API_KEY"))


def is_junk_chunk(text: str) -> bool:
    """True for bibliography / reference-list fragments that add noise to retrieval."""
    if len(_CITATION_LINE_RE.findall(text)) >= 2:
        return True
    return len(_URL_RE.findall(text)) >= 2 and len(text) < 600


def _get_client():
    global _client
    if _client is None:
        import cohere  # imported lazily so the app still runs without the package

        _client = cohere.ClientV2(api_key=os.environ["COHERE_API_KEY"])
    return _client


def _log_scores(query: str, docs: list, results: list, kept: list) -> None:
    """Append one JSON line per rerank call to RERANK_LOG_FILE (if set) for threshold tuning."""
    path = os.getenv("RERANK_LOG_FILE")
    if not path:
        return
    kept_idx = {r.index for r in kept}
    record = {
        "query": query,
        "results": [
            {
                "score": round(float(r.relevance_score), 4),
                "kept": r.index in kept_idx,
                "text": docs[r.index].page_content[:160].replace("\n", " "),
            }
            for r in results
        ],
    }
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        logger.warning("Could not write rerank log to %s", path)


def rerank(
    query: str,
    docs: list,
    top_n: int = RERANK_TOP_N,
    client=None,
    min_score: float | None = None,
    min_keep: int | None = None,
    min_ratio: float | None = None,
) -> list:
    """Return up to `top_n` docs most relevant to `query`, best first.

    Chunks are dropped if they score below `min_score` (env RERANK_MIN_SCORE, default 0 = off)
    or below `min_ratio` x the best score (env RERANK_MIN_RATIO, default 0 = off). The ratio
    adapts to each question: broad questions keep all chunks, narrow ones keep only the best.
    At least `min_keep` (env RERANK_MIN_KEEP, default 2) are always kept.
    `docs` are objects with a `page_content` attribute (LangChain Documents).
    Falls back to the original order on any error.
    """
    if min_score is None:
        min_score = float(os.getenv("RERANK_MIN_SCORE", "0"))
    if min_ratio is None:
        min_ratio = float(os.getenv("RERANK_MIN_RATIO", "0"))
    if min_keep is None:
        min_keep = int(os.getenv("RERANK_MIN_KEEP", "2"))
    if not docs:
        return []
    top_n = max(1, min(top_n, len(docs)))
    if len(docs) <= 1:
        return list(docs)
    try:
        client = client or _get_client()
        response = client.rerank(
            model=COHERE_RERANK_MODEL,
            query=query,
            documents=[d.page_content for d in docs],
            top_n=top_n,
        )
        results = list(response.results)
        best = results[0].relevance_score if results else 0.0
        cutoff = max(min_score, min_ratio * best)
        kept = [r for r in results if r.relevance_score >= cutoff]
        if len(kept) < min_keep:
            kept = results[: max(1, min_keep)]
        _log_scores(query, docs, results, kept)
        ranked = [docs[r.index] for r in kept]
        return ranked or list(docs[:top_n])
    except Exception:  # network, auth, quota, bad model name... never break retrieval
        logger.warning("Cohere rerank failed; using vector-search order", exc_info=True)
        return list(docs[:top_n])
