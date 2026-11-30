"""Two-layer deduplication.

Layer 1 - hash (implemented): normalize title+url, SHA-256 fingerprint.
  Catches exact reposts and cross-posts of the same link, even when the
  title differs in case, punctuation, or trailing whitespace.

Layer 2 - similarity (implemented): near-duplicate detection over
  normalized text. The score blends token-set Jaccard (dominant: a
  rewrite shuffles word order, so order must not dominate) with
  word-3-gram shingle Jaccard (adds order sensitivity), computed over
  lightly stemmed tokens. Catches the same story rewritten with a
  different headline - the case hash dedupe cannot see.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
import urllib.parse

from .models import Item

_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize_text(text: str) -> str:
    """Lowercase, strip accents/punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = _PUNCT.sub(" ", text.lower())
    return _WS.sub(" ", text).strip()


def canonical_url(url: str) -> str:
    """Canonicalize a URL for fingerprinting: lowercase host, drop tracking
    params (utm_*, ref, fbclid...), drop fragment and trailing slash."""
    parts = urllib.parse.urlsplit((url or "").strip())
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/") or "/"
    query = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(parts.query)
        if not (k.startswith("utm_") or k in {"ref", "fbclid", "gclid", "mc_cid"})
    ]
    return urllib.parse.urlunsplit(
        (parts.scheme.lower() or "https", host, path, urllib.parse.urlencode(query), "")
    )


def content_hash(item: Item) -> str:
    """SHA-256 fingerprint over normalized title + canonical URL."""
    payload = normalize_text(item.title) + "\n" + canonical_url(item.url)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def hash_dedupe(items: list[Item]) -> list[Item]:
    """Layer 1: drop items whose content hash was already seen.

    First occurrence wins; input order is preserved.
    """
    seen: set[str] = set()
    unique: list[Item] = []
    for item in items:
        h = content_hash(item)
        if h in seen:
            continue
        seen.add(h)
        unique.append(item)
    return unique


def _stem(token: str) -> str:
    """Crude plural stemmer for similarity tokens only.

    Consistent on both sides of a comparison, so 'raises'/'raise' and
    'expands'/'expand' meet. Never used for display or hashing.
    """
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _sim_tokens(text: str) -> list[str]:
    return [_stem(t) for t in normalize_text(text).split()]


def _shingle_set(tokens: list[str], size: int = 3) -> set[tuple[str, ...]]:
    if not tokens:
        return set()
    if len(tokens) < size:
        return {tuple(tokens)}
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def _jaccard(a: set | frozenset, b: set | frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def sim_profile(text: str) -> tuple[frozenset, frozenset]:
    """Precomputed (token set, 3-gram shingle set) for repeated comparisons."""
    toks = _sim_tokens(text)
    return frozenset(toks), frozenset(_shingle_set(toks))


def profile_similarity(a: tuple[frozenset, frozenset], b: tuple[frozenset, frozenset]) -> float:
    """text_similarity over two sim_profile() results."""
    if not a[0] or not b[0]:
        return 0.0
    return 0.7 * _jaccard(a[0], b[0]) + 0.3 * _jaccard(a[1], b[1])


def text_similarity(text_a: str, text_b: str) -> float:
    """Near-duplicate score in [0.0, 1.0] between two raw texts.

    0.7 * token-set Jaccard + 0.3 * word-3-gram shingle Jaccard over
    normalized, lightly stemmed tokens of title+body text.
    """
    return profile_similarity(sim_profile(text_a), sim_profile(text_b))


def _item_text(item: Item) -> str:
    return (item.title or "") + " " + (item.text or "")


def similarity(a: Item, b: Item) -> float:
    """Layer-2 similarity between two items (title + body text)."""
    return text_similarity(_item_text(a), _item_text(b))


def find_similar(
    item: Item, candidates: list[Item], threshold: float = 0.5
) -> list[tuple[Item, float]]:
    """Candidates similar to `item`, best first: [(candidate, score)].

    Only scores >= threshold are returned. Items sharing the item's
    layer-1 content hash (the item itself, exact reposts) are skipped -
    layer 2 is about rewrites, not copies.
    """
    own_hash = content_hash(item)
    scored: list[tuple[Item, float]] = []
    for cand in candidates:
        if content_hash(cand) == own_hash:
            continue
        score = similarity(item, cand)
        if score >= threshold:
            scored.append((cand, score))
    scored.sort(key=lambda pair: pair[1], reverse=True)
    return scored


def similarity_dedupe(items: list[Item], threshold: float = 0.6) -> list[Item]:
    """Layer 2: greedy near-duplicate removal via text similarity.

    First occurrence wins: an item is dropped when its similarity to
    any already-kept item is >= threshold. The default (0.6) is
    calibrated for headline rewrites - exact and near-exact copies are
    layer 1's job and score ~1.0 here as well.
    """
    kept: list[Item] = []
    for item in items:
        if any(similarity(item, other) >= threshold for other in kept):
            continue
        kept.append(item)
    return kept
