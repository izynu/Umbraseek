"""Provider registry.

The registry is the single place that knows which adapters exist. It builds
adapters lazily against a shared HTTP client, so a disabled provider costs
nothing and a broken constructor cannot take down the CLI.
"""

from __future__ import annotations

from typing import Callable

from .base import BaseProvider, ProviderCategory, ProviderHealth

_FACTORIES: dict[str, Callable[..., BaseProvider]] = {}


def register(name: str, factory: Callable[..., BaseProvider]) -> None:
    _FACTORIES[name] = factory


def _load_builtin() -> None:
    if _FACTORIES:
        return
    from .ahmia import AhmiaProvider
    from .onionland import OnionLandProvider
    from .tor66 import Tor66Provider

    register("ahmia", AhmiaProvider)
    register("tor66", Tor66Provider)
    register("onionland", OnionLandProvider)


def all_providers() -> dict[str, Callable[..., BaseProvider]]:
    _load_builtin()
    return dict(_FACTORIES)


def provider_names() -> list[str]:
    return sorted(all_providers())


def build(name: str, *, client=None, min_interval: float = 1.0, timeout: float = 30.0) -> BaseProvider:
    _load_builtin()
    if name not in _FACTORIES:
        raise KeyError(f"unknown provider: {name}")
    return _FACTORIES[name](client=client, min_interval=min_interval, timeout=timeout)


def provider_metadata() -> list[dict]:
    _load_builtin()
    out = []
    for name, factory in sorted(_FACTORIES.items()):
        meta = getattr(factory, "meta", None)
        if meta is None:
            # introspect a zero-arg instance only when safe
            try:
                meta = factory().meta
            except Exception:
                continue
        out.append({
            "name": meta.name,
            "display_name": meta.display_name,
            "category": meta.category.value,
            "requires_tor": meta.requires_tor,
            "docs_url": meta.docs_url,
            "source_url": meta.source_url,
            "integration": meta.integration,
            "attribution": meta.attribution,
            "notes": meta.notes,
            "capabilities": list(meta.capabilities),
        })
    return out
