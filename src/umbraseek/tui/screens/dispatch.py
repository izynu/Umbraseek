"""Screen dispatch.

Every leaf node in the menu tree names a screen id. This module maps that id to
a builder function. A missing id is a bug in the tree, and the app surfaces it
rather than showing an empty panel.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from textual.widget import Widget


@dataclass
class ScreenContext:
    app: object
    node: object
    settings: object
    db: object
    jobs: object
    tor_status: object

    @property
    def tor_usable(self) -> bool:
        return bool(getattr(self.tor_status, "usable", False))


_BUILDERS: dict[str, Callable[[ScreenContext], Widget]] = {}


def register(screen_id: str):
    def decorator(fn):
        _BUILDERS[screen_id] = fn
        return fn

    return decorator


def build_screen(screen_id: str):
    """Resolve a menu node's screen id to a builder.

    Builders are registered under the menu key that fronts them, so both the
    node key (for example 'ss.full') and the screen id (for example 'ss_full')
    resolve to the same builder.
    """
    _ensure_loaded()
    if screen_id in _BUILDERS:
        return _BUILDERS[screen_id]
    node_key = screen_id.replace("_", ".")
    return _BUILDERS.get(node_key)


def registered() -> dict[str, Callable]:
    _ensure_loaded()
    return dict(_BUILDERS)


def _ensure_loaded() -> None:
    if _BUILDERS:
        return
    from . import browse, export, finder, help_screens, manage, research, settings_screens, topic  # noqa: F401
