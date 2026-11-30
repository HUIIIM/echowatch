"""Collectors: one module per source, one shared interface."""

from .base import BaseCollector
from .bluesky import BlueskyCollector
from .from_config import (
    ConfigCollector,
    ConfigError,
    SourceConfig,
    collector_from_config,
    discover_collectors,
    discover_configs,
    load_config,
)
from .gdelt import GDELTCollector
from .hn import HNCollector
from .reddit import RedditCollector
from .rss import RSSCollector
from .web import WebCollector

__all__ = [
    "BaseCollector",
    "BlueskyCollector",
    "ConfigCollector",
    "ConfigError",
    "GDELTCollector",
    "HNCollector",
    "RedditCollector",
    "RSSCollector",
    "SourceConfig",
    "WebCollector",
    "collector_from_config",
    "discover_collectors",
    "discover_configs",
    "load_config",
]
