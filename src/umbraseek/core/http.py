"""HTTP client factory.

One place decides how requests leave the machine. When Tor is available every
request goes through the SOCKS proxy with remote DNS (`socks5h` semantics via
httpx's socks5 transport, which delegates name resolution to the proxy). When
Tor is disabled, clearnet requests are direct and onion requests fail fast with
a clear error rather than being attempted on the wrong network.
"""

from __future__ import annotations

import httpx

from ..config.settings import Settings
from ..tor.manager import TorStatus


class ClearnetOnlyError(RuntimeError):
    """Raised when an onion URL is requested without a Tor connection."""


def user_agent(settings: Settings) -> str:
    return settings.verify.user_agent


def build_client(settings: Settings, tor: TorStatus | None = None, *, for_onion: bool = False) -> httpx.AsyncClient:
    headers = {
        "User-Agent": user_agent(settings),
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en;q=0.8",
    }
    proxy = None
    if tor is not None and tor.usable:
        # socks5:// (not socks5h) is httpx's spelling for "let the proxy resolve
        # names". httpx maps this scheme onto its SOCKS transport with remote
        # DNS, so a .onion name is never handed to the local resolver.
        proxy = httpx.Proxy(tor.proxy_url)
    elif for_onion:
        raise ClearnetOnlyError("onion requests require a Tor connection")
    limits = httpx.Limits(max_connections=16, max_keepalive_connections=8)
    return httpx.AsyncClient(
        proxy=proxy,
        headers=headers,
        timeout=httpx.Timeout(settings.verify.timeout),
        follow_redirects=False,
        limits=limits,
        trust_env=False,
    )
