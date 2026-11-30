"""Tests for the C2 config-driven collector loader.

Covers: valid configs load (rss + json_api), the shipped templates all
validate, and the three classic bad configs (missing required field,
unknown type, bad url_template) each fail with a precise ConfigError.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.collectors.base import BaseCollector
from echowatch.collectors.from_config import (
    ConfigCollector,
    ConfigError,
    _parse_datetime,
    collector_from_config,
    discover_configs,
    load_config,
)

ROOT = Path(__file__).resolve().parents[1]

RSS_TOML = """
name = "demo-rss"
type = "rss"
url_template = "https://example.com/feed.xml"
cadence_minutes = 45

[fields]
title = "title"
url = "link"
"""

JSON_TOML = """
name = "demo-api"
type = "json_api"
url_template = "https://api.example.com/search?q={keyword}"
items_path = "results"
"""


def write_tmp(text: str) -> Path:
    fd, path = tempfile.mkstemp(suffix=".toml")
    with open(fd, "w") as fh:
        fh.write(text)
    return Path(path)


def expect_config_error(text: str, needle: str) -> None:
    path = write_tmp(text)
    try:
        load_config(path)
    except ConfigError as exc:
        assert needle in str(exc), f"expected {needle!r} in error, got: {exc}"
        return
    raise AssertionError(f"expected ConfigError containing {needle!r}, load succeeded")


def test_valid_rss_config_loads():
    cfg = load_config(write_tmp(RSS_TOML))
    assert cfg.name == "demo-rss"
    assert cfg.type == "rss"
    assert cfg.cadence_minutes == 45
    # default fills in for fields the config did not list
    assert cfg.field_path("published") == "pubDate"
    assert cfg.field_path("title") == "title"


def test_valid_json_config_loads_and_instantiates():
    collector = collector_from_config(write_tmp(JSON_TOML))
    assert isinstance(collector, ConfigCollector)
    assert isinstance(collector, BaseCollector)
    assert collector.source_id == "demo-api"
    assert collector.config.items_path == "results"


def test_shipped_templates_all_validate():
    templates = sorted((ROOT / "configs" / "templates").glob("*.toml"))
    assert len(templates) >= 3, templates
    names = {load_config(t).name for t in templates}
    assert names == {"my-rss", "my-json-api", "gdelt"}


def test_missing_required_field_rejected():
    no_url = 'name = "x"\ntype = "rss"\n'
    expect_config_error(no_url, "missing required field 'url_template'")
    no_name = 'type = "rss"\nurl_template = "https://example.com/f"\n'
    expect_config_error(no_name, "missing required field 'name'")


def test_unknown_type_rejected():
    bad = 'name = "x"\ntype = "xml"\nurl_template = "https://example.com/f"\n'
    expect_config_error(bad, "unknown type 'xml'")


def test_bad_url_template_rejected():
    placeholder = (
        'name = "x"\ntype = "rss"\n'
        'url_template = "https://example.com/feed?q={query}"\n'
    )
    expect_config_error(placeholder, "unsupported placeholder")
    no_scheme = 'name = "x"\ntype = "rss"\nurl_template = "example.com/feed"\n'
    expect_config_error(no_scheme, "does not produce a valid http(s) URL")


def test_duplicate_source_name_rejected():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "a.toml").write_text(RSS_TOML)
        (p / "b.toml").write_text(RSS_TOML)
        try:
            discover_configs(p)
        except ConfigError as exc:
            assert "duplicate source name" in str(exc)
            return
        raise AssertionError("expected duplicate-name ConfigError")


def test_datetime_formats():
    assert _parse_datetime(1696800000) is not None  # epoch seconds
    assert _parse_datetime(1696800000000) is not None  # epoch ms
    assert _parse_datetime("2023-10-09T12:00:00Z") is not None  # ISO
    assert _parse_datetime("Mon, 09 Oct 2023 12:00:00 GMT") is not None  # RFC 822
    assert _parse_datetime("20231009T120000Z") is not None  # GDELT
    assert _parse_datetime("not a date") is None
    assert _parse_datetime(None) is None


if __name__ == "__main__":
    tests = [
        (name, fn)
        for name, fn in sorted(globals().items())
        if name.startswith("test_") and callable(fn)
    ]
    failures = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failures}/{len(tests)} passed")
    raise SystemExit(1 if failures else 0)
