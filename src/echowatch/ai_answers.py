"""AI answer visibility (G5): what language models say about a brand.

In the agent era, the answer a model gives about you is a new kind of
mention. This module asks the configured LLM a fixed set of buyer-style
questions per scope (a subscription name or keyword), stores each answer
as a dated snapshot, and scores it with the same lexicon baseline the
rest of the dashboard uses - so a run today and a run next month are
directly comparable.

Kept apart from collected mentions on purpose (own table, own page):
a model's answer is not a mention of record and must never inflate
mention counts, spikes or alerts. Every answer is labeled with the
model that produced it and shown as "model answer, not fact".

Snapshots are unique per (scope, model, question, day): re-running on
the same day replaces nothing and adds nothing.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .analysis import llm as llm_layer
from .analysis.sentiment import lexicon_score
from .workspace import term_in

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_key TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    day TEXT NOT NULL,
    asked_at TEXT NOT NULL,
    UNIQUE (scope, model, prompt_key, day)
);
"""

#: (key, question template). Fixed wording = comparable over time.
PROMPTS = [
    ("overview", "In 3-5 sentences, what is {scope} and what is it known for?"),
    ("risks", "What are the main criticisms, risks or complaints about {scope}? Be specific and brief."),
    ("alternatives", ("I am evaluating options in the same category as {scope}. Which 5 products or "
                      "companies would you recommend, in order, and why? One line each.")),
]

SYSTEM = "You are a neutral market analyst. Answer plainly; say so if you are unsure."


@dataclass
class Answer:
    scope: str
    model: str
    prompt_key: str
    question: str
    answer: str
    day: str
    asked_at: str

    @property
    def score(self) -> float:
        return lexicon_score(self.answer).score

    @property
    def mentions_scope(self) -> bool:
        return term_in(self.scope, " ".join(self.answer.lower().split()))

    @property
    def rank_in_alternatives(self) -> int | None:
        """1-based line where the scope first appears in the alternatives answer."""
        if self.prompt_key != "alternatives":
            return None
        lines = [ln for ln in self.answer.splitlines() if ln.strip()]
        for n, line in enumerate(lines, 1):
            if term_in(self.scope, " ".join(line.lower().split())):
                return n
        return None


def connect(db_path: str) -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def ask(db_path: str, scope: str, now: datetime | None = None, chat=None,
        models: list[str] | None = None) -> tuple[int, int, str]:
    """Ask every prompt for `scope`, once per model. Returns (stored, failed, models).

    `chat(question, system, model)` defaults to the configured LLM
    (analysis.llm.chat_text); tests pass a stub. `models` defaults to
    ECHOWATCH_LLM_MODELS / ECHOWATCH_LLM_MODEL. Without an API key nothing
    is asked and nothing stored.
    """
    if chat is None:
        if not llm_layer.llm_available():
            return 0, 0, ""
        chat = llm_layer.chat_text
    models = models or llm_layer.configured_models()
    now = now or datetime.now(timezone.utc)
    stored = failed = 0
    conn = connect(db_path)
    try:
        for model in models:
            for key, template in PROMPTS:
                question = template.format(scope=scope)
                answer = chat(question, SYSTEM, model)
                if not answer:
                    failed += 1
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO ai_answers (scope, model, prompt_key, question, answer, day,"
                    " asked_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (scope, model, key, question, answer.strip(), now.date().isoformat(), now.isoformat()))
                stored += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return stored, failed, ", ".join(models)


def answers(db_path: str, scope: str | None = None) -> list[Answer]:
    conn = connect(db_path)
    try:
        sql = "SELECT * FROM ai_answers"
        args: tuple = ()
        if scope:
            sql += " WHERE scope = ?"
            args = (scope,)
        sql += " ORDER BY day DESC, scope, model, prompt_key"
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    return [Answer(r["scope"], r["model"], r["prompt_key"], r["question"], r["answer"], r["day"],
                   r["asked_at"]) for r in rows]


def scopes(db_path: str) -> list[str]:
    conn = connect(db_path)
    try:
        return [r[0] for r in conn.execute("SELECT DISTINCT scope FROM ai_answers ORDER BY scope")]
    finally:
        conn.close()


def recommendation_share(db_path: str, brands: list[str]) -> dict:
    """AI share of recommendation across the latest 'alternatives' answers.

    For every (scope, model) pair, take its most recent alternatives answer;
    for each brand, count in how many of those answers it appears and its
    mean line rank when it does. This is the answer-engine counterpart of
    share of voice: when a buyer asks a model for options, who is named,
    and how high.
    """
    latest: dict[tuple[str, str], Answer] = {}
    for a in answers(db_path):  # newest day first
        if a.prompt_key == "alternatives":
            latest.setdefault((a.scope, a.model), a)
    total = len(latest)
    rows: list[dict[str, Any]] = []
    for brand in brands:
        ranks = []
        for a in latest.values():
            lines = [ln for ln in a.answer.splitlines() if ln.strip()]
            for n, line in enumerate(lines, 1):
                if term_in(brand, " ".join(line.lower().split())):
                    ranks.append(n)
                    break
        rows.append({
            "brand": brand, "named_in": len(ranks), "of": total,
            "share": len(ranks) / total if total else None,
            "mean_rank": sum(ranks) / len(ranks) if ranks else None,
        })
    rows.sort(key=lambda r: (-(r["share"] or 0), r["mean_rank"] or 99))
    return {"answers": total, "models": sorted({m for _, m in latest}), "rows": rows}
