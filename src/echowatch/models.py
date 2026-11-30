"""Shared data model for collected mentions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Item:
    """One mention collected from a source."""

    source: str  # e.g. "hn", "rss", "gdelt", "reddit", "bluesky"
    external_id: str  # id assigned by the source platform
    title: str
    url: str
    author: str = ""
    text: str = ""
    published_at: datetime | None = None
    raw: dict = field(default_factory=dict)
