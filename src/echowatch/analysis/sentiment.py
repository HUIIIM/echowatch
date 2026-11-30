"""Sentiment scoring (A1): lexicon baseline + pluggable LLM backend.

Two backends, one contract - a score in [-1.0, +1.0]:

- **lexicon** (default, offline): a small built-in English sentiment
  lexicon with per-word weights and a negation window. Always
  available, deterministic, and honest about what it is: a baseline.
- **llm**: used only when ECHOWATCH_LLM_API_KEY is configured (see
  analysis/llm.py). Any LLM failure falls back to the lexicon.

`score_item_detailed` reports which backend actually produced the
score; nothing is ever labeled "llm" that the lexicon produced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone

from ..dedupe import normalize_text
from ..models import Item
from . import llm as llm_layer

# ---------------------------------------------------------------------------
# Lexicon baseline. Weights: 2 = strong, 1 = mild. Word forms are
# post-normalization tokens (lowercase, punctuation stripped).
# ---------------------------------------------------------------------------

_POSITIVE: dict[str, int] = {}
_NEGATIVE: dict[str, int] = {}

for _w in (
    "excellent amazing outstanding fantastic superb brilliant exceptional "
    "remarkable thrilled delighted wonderful perfect love loved loves "
    "breakthrough revolutionary soar soars soaring surge surges booming "
    "triumph wins winning winner victory beat beats stunning gorgeous"
).split():
    _POSITIVE[_w] = 2
for _w in (
    "good great nice strong growth grow grows growing profit profits "
    "gain gains gained rise rises rising rose success successful succeed "
    "improve improves improved improvement better best launch launches "
    "launched support supports welcome welcomes happy glad pleased proud "
    "hope hopes hopeful progress advance advances opportunity benefit "
    "benefits positive favor favours approval approve approved popular "
    "efficiency efficient innovation innovative smart powerful fast "
    "faster leading leader boost boosts boosted raise raises raised win "
    "expand expands expanding partnership deal deals invest invests "
    "investment hire hires hiring adopt adopts adoption praise praised"
).split():
    _POSITIVE.setdefault(_w, 1)
for _w in (
    "terrible awful horrible disastrous disaster catastrophic worst "
    "devastating collapse collapses collapsed crash crashes crashed "
    "plunge plunges plunged furious outrage scandal fraud lawsuit "
    "bankrupt bankruptcy devastating deadly fatal kills killed crisis "
    "emergency fail fails failing failure risk risks"
).split():
    _NEGATIVE[_w] = 2
for _w in (
    "bad poor weak decline declines declining drop drops dropped fall "
    "falls falling fell loss losses lose loses lost cut cuts cutting "
    "layoff layoffs fired fires problem problems issue issues concern "
    "concerns worried worry fear fears threat threats warn warns warning "
    "delay delays delayed ban bans banned block blocks blocked restrict "
    "restrictions sue sues sued charge charges charged arrest arrested "
    "investigation investigate probe hack hacked breach leak leaks "
    "damage damaged harm hurt hurts angry anger criticize criticized "
    "criticism blame blames accuse accused doubt doubts uncertain "
    "uncertainty difficult struggle struggles struggling slow slower "
    "downside negative controversy controversial dispute disputes"
).split():
    _NEGATIVE.setdefault(_w, 1)

_NEGATORS = {
    "not", "no", "never", "none", "neither", "nor", "without", "hardly",
    "barely", "isnt", "arent", "wasnt", "werent", "dont", "doesnt",
    "didnt", "wont", "cant", "cannot", "couldnt", "shouldnt", "wouldnt",
}


@dataclass
class SentimentResult:
    score: float  # -1.0 .. +1.0
    backend: str  # "lexicon" | "llm"
    pos: float = 0.0  # weighted positive evidence (lexicon path)
    neg: float = 0.0  # weighted negative evidence (lexicon path)


def _tokens(text: str) -> list[str]:
    # Fold contractions first so "don't" becomes the token "dont",
    # which the negator set can see (normalize_text would split it).
    return normalize_text((text or "").replace("'", "")).split()


def _lexicon_score(tokens: list[str]) -> SentimentResult:
    pos = neg = 0.0
    for i, tok in enumerate(tokens):
        weight = _POSITIVE.get(tok, 0) - _NEGATIVE.get(tok, 0)
        if weight == 0:
            continue
        # Negation window: a negator within the 2 preceding tokens
        # flips the sign ("not good", "never a success").
        if any(t in _NEGATORS for t in tokens[max(0, i - 2) : i]):
            weight = -weight
        if weight > 0:
            pos += weight
        else:
            neg += -weight
    raw = pos - neg
    score = raw / (abs(raw) + 3.0) if raw else 0.0
    return SentimentResult(score=score, backend="lexicon", pos=pos, neg=neg)


def lexicon_evidence(text: str) -> list[tuple[str, int, bool]]:
    """The words that moved the lexicon score: (word, signed weight, negated).

    Same walk as _lexicon_score, kept beside it so the explanation on a
    mention's page can never drift from the number it explains.
    """
    tokens = _tokens(text)
    out: list[tuple[str, int, bool]] = []
    for i, tok in enumerate(tokens):
        weight = _POSITIVE.get(tok, 0) - _NEGATIVE.get(tok, 0)
        if weight == 0:
            continue
        negated = any(t in _NEGATORS for t in tokens[max(0, i - 2) : i])
        out.append((tok, -weight if negated else weight, negated))
    return out


def lexicon_score(text: str) -> SentimentResult:
    """Score one raw text with the lexicon baseline."""
    return _lexicon_score(_tokens(text))


def backend_name() -> str:
    """The backend `score_item_detailed` will try first."""
    return "llm" if llm_layer.llm_available() else "lexicon"


def score_item_detailed(item: Item) -> SentimentResult:
    """Score one item, reporting the backend that produced the score.

    LLM first when configured; on any LLM failure, the lexicon result
    is returned with backend="lexicon" - never mislabeled.
    Headline tokens count double: in monitoring data the headline is
    where the sentiment lives.
    """
    if llm_layer.llm_available():
        prompt = (
            "Score the sentiment of this news mention for the subject "
            "it reports on. Reply with a JSON object only: "
            '{"score": number in [-1, 1]} where -1 is very negative '
            "and +1 is very positive.\n"
            + llm_layer.fence(f"Title: {item.title}\nText: {item.text[:2000]}")
        )
        data = llm_layer.chat_json(
            prompt, system="You are a media-monitoring analyst. " + llm_layer.UNTRUSTED_RULE
        )
        if data is not None:
            try:
                score = max(-1.0, min(1.0, float(data["score"])))
                return SentimentResult(score=score, backend="llm")
            except (KeyError, TypeError, ValueError):
                pass  # fall through to the lexicon baseline
    tokens = _tokens(item.title) * 2 + _tokens(item.text)
    return _lexicon_score(tokens)


def score_item(item: Item) -> float:
    """Return the sentiment score of one item in [-1.0, +1.0]."""
    return score_item_detailed(item).score


def trend(items: list[Item]) -> list[tuple[str, float]]:
    """Daily mean sentiment series: list of (ISO date, mean score).

    Items without a publish time are skipped; days are UTC calendar
    days, sorted ascending.
    """
    by_day: dict[str, list[float]] = {}
    for item in items:
        if item.published_at is None:
            continue
        pub = item.published_at
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        day = pub.astimezone(timezone.utc).date().isoformat()
        by_day.setdefault(day, []).append(score_item(item))
    return [
        (day, round(sum(scores) / len(scores), 4))
        for day, scores in sorted(by_day.items())
    ]
