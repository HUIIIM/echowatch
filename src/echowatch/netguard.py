"""Egress guard: every outbound request EchoWatch makes on an operator's or
a visitor's behalf goes through here (webhooks, config sources, RSS feeds,
seed pages, live search).

A listening tool fetches URLs that other people chose - a feed in a TOML
file, a webhook pasted into a form, a link harvested from a page. Without a
check, any of those can point at the host itself, the LAN, or a cloud
metadata service (169.254.169.254) and turn the collector into a proxy
(SSRF). The rules:

- only http(s);
- the host must not resolve to a loopback, private, link-local, multicast,
  reserved or unspecified address (literal IPs are checked without DNS;
  names are resolved with getaddrinfo and every answer must pass);
- every redirect hop is checked again before it is followed;
- a name that does not resolve is let through: the connection fails on its
  own, and tests that stub urlopen never reach the network.

Self-hosters with webhooks or feeds on their own LAN set
ECHOWATCH_ALLOW_PRIVATE_URLS=1 (documented in docs/configuration.md); the
sandbox and demo never do.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import urllib.error
import urllib.parse
import urllib.request

_LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


class BlockedURL(ValueError):
    """The URL points somewhere EchoWatch must not fetch."""


def private_allowed() -> bool:
    return os.environ.get("ECHOWATCH_ALLOW_PRIVATE_URLS", "").strip().lower() in ("1", "true", "yes", "on")


def _bad_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_multicast
            or ip.is_reserved or ip.is_unspecified)


def check_url(url: str, allow_private: bool | None = None) -> None:
    """Raise BlockedURL when `url` must not be fetched; return None when it may."""
    parts = urllib.parse.urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https"):
        raise BlockedURL("only http(s) URLs can be fetched")
    host = (parts.hostname or "").strip("[]").lower()
    if not host:
        raise BlockedURL("URL has no host")
    if allow_private is None:
        allow_private = private_allowed()
    if allow_private:
        return
    if host in _LOCAL_NAMES or host.endswith(".localhost"):
        raise BlockedURL(f"{host} is the local machine")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if _bad_address(ip):
            raise BlockedURL(f"{host} is a private or local address")
        return
    try:
        answers = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80),
                                     proto=socket.IPPROTO_TCP)
    except (socket.gaierror, OSError):
        return  # unresolvable: the request itself will fail, nothing to protect
    for _family, _type, _proto, _canon, sockaddr in answers:
        try:
            resolved = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            continue
        if _bad_address(resolved):
            raise BlockedURL(f"{host} resolves to a private or local address ({resolved})")


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    """Re-check every Location before it is followed (each hop can land anywhere)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Installed process-wide so that every urllib call in the package re-checks
# redirect targets; the first hop is checked explicitly by urlopen() below.
urllib.request.install_opener(urllib.request.build_opener(_GuardedRedirects))


def urlopen(request: urllib.request.Request | str, timeout: float | None = None):
    """Drop-in for urllib.request.urlopen with the guard on the first and every later hop.

    Delegates to urllib.request.urlopen looked up at call time, so tests that
    stub that function keep working without touching the network.
    """
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    check_url(url)
    return urllib.request.urlopen(request, timeout=timeout)
