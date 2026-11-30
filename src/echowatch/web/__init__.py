"""Web dashboard package: the browser display surface for EchoWatch.

Pairs with report/ (the periodic-brief surface): same data, two
shapes - dashboard for interactive browsing, briefs for reading.
"""

from .app import create_app

__all__ = ["create_app"]
