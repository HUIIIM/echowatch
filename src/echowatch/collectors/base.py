"""Unified collector interface.

Every source implements:

    fetch(keyword: str, since: datetime | None) -> list[Item]

Collectors only fetch and normalize. Deduping and storage happen downstream.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from ..models import Item


class BaseCollector(ABC):
    #: short source id, stored on every Item ("hn", "rss", ...)
    source_id: str = "base"

    @abstractmethod
    def fetch(self, keyword: str, since: datetime | None = None) -> list[Item]:
        """Return mentions of `keyword` published at/after `since`."""
        raise NotImplementedError
