"""Application paths and configuration.

Everything lives under a single application home (default ~/.umbraseek) so that
uninstall can remove exactly what install created. The database can be moved to
a user-chosen location; that path is recorded in the installation manifest.
"""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

APP_NAME = "umbraseek"
APP_DISPLAY_NAME = "Umbraseek"
APP_VERSION = "1.0.0"
TAGLINE = "Topic-based search. Verified discovery. Organized intelligence."
REPO_URL = "https://github.com/izynu/Umbraseek"
SITE_URL = "https://izynu.github.io/Umbraseek"


def app_home() -> Path:
    """Resolve the application home directory.

    Precedence: UMBRASEEK_HOME env var, then XDG data home, then ~/.umbraseek.
    """
    override = os.environ.get("UMBRASEEK_HOME")
    if override:
        return Path(override).expanduser().resolve()
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return (Path(xdg) / APP_NAME).expanduser().resolve()
    return (Path.home() / f".{APP_NAME}").resolve()


@dataclass
class TorSettings:
    mode: str = "auto"  # auto | socks | tor_binary | disabled
    socks_host: str = "127.0.0.1"
    socks_port: int = 9050
    control_port: int = 9051
    tor_binary: str = ""
    startup_timeout: float = 45.0
    request_timeout: float = 30.0
    allow_clearnet_fallback: bool = False
    circuit_rotation_minutes: int = 0


@dataclass
class SearchSettings:
    default_variation_limit: int = 8
    per_provider_result_limit: int = 20
    max_concurrency: int = 6
    provider_timeout: float = 30.0
    provider_retries: int = 1
    per_provider_min_interval: float = 1.0


@dataclass
class CrawlSettings:
    max_depth: int = 1
    max_pages: int = 40
    max_links_per_page: int = 60
    same_origin_only: bool = True
    max_response_bytes: int = 1_000_000
    respect_robots: bool = True
    max_concurrency: int = 3


@dataclass
class VerifySettings:
    timeout: float = 20.0
    follow_redirects: bool = False
    user_agent: str = f"{APP_DISPLAY_NAME}/{APP_VERSION} (local OSINT research)"
    max_redirects: int = 3


@dataclass
class UISettings:
    theme: str = "umbraseek-dark"
    monochrome: bool = False
    reduced_motion: bool = False
    show_banner: bool = True
    page_size: int = 20


@dataclass
class PrivacySettings:
    store_page_text: bool = False
    store_raw_html: bool = False
    retention_days: int = 0  # 0 = keep until deleted
    log_level: str = "INFO"
    redact_hosts_in_logs: bool = False


@dataclass
class DashboardSettings:
    host: str = "127.0.0.1"
    port: int = 8731
    require_token: bool = False
    token: str = ""


@dataclass
class Settings:
    tor: TorSettings = field(default_factory=TorSettings)
    search: SearchSettings = field(default_factory=SearchSettings)
    crawl: CrawlSettings = field(default_factory=CrawlSettings)
    verify: VerifySettings = field(default_factory=VerifySettings)
    ui: UISettings = field(default_factory=UISettings)
    privacy: PrivacySettings = field(default_factory=PrivacySettings)
    dashboard: DashboardSettings = field(default_factory=DashboardSettings)
    enabled_providers: list[str] = field(default_factory=lambda: ["ahmia"])
    schema_version: int = 1

    @property
    def home(self) -> Path:
        return app_home()

    @property
    def config_path(self) -> Path:
        return self.home / "config" / "settings.yaml"

    @property
    def db_path(self) -> Path:
        override = os.environ.get("UMBRASEEK_DB")
        if override:
            return Path(override).expanduser()
        return self.home / "data" / "research.db"

    @property
    def log_dir(self) -> Path:
        return self.home / "logs"

    @property
    def exports_dir(self) -> Path:
        return self.home / "exports"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    def ensure_dirs(self) -> None:
        for path in (self.config_path.parent, self.db_path.parent, self.log_dir, self.exports_dir, self.cache_dir):
            path.mkdir(parents=True, exist_ok=True)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if hasattr(value, "__dataclass_fields__"):
                out[f.name] = {k: getattr(value, k) for k in value.__dataclass_fields__}
            else:
                out[f.name] = value
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        inst = cls()
        for f in fields(cls):
            if f.name not in data:
                continue
            current = getattr(inst, f.name)
            value = data[f.name]
            if hasattr(current, "__dataclass_fields__") and isinstance(value, dict):
                for k, v in value.items():
                    if hasattr(current, k):
                        setattr(current, k, v)
            else:
                setattr(inst, f.name, value)
        return inst

    def save(self) -> None:
        self.ensure_dirs()
        tmp = self.config_path.with_suffix(".yaml.tmp")
        tmp.write_text(yaml.safe_dump(self.to_dict(), sort_keys=False), encoding="utf-8")
        tmp.replace(self.config_path)

    @classmethod
    def load(cls) -> "Settings":
        path = app_home() / "config" / "settings.yaml"
        if path.exists():
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                return cls.from_dict(raw)
            except (yaml.YAMLError, OSError) as exc:
                sys.stderr.write(f"warning: could not read settings ({exc}); using defaults\n")
        return cls()


def platform_info() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "distro": _distro(),
    }


def _distro() -> str:
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        return platform.platform()
    for line in text.splitlines():
        if line.startswith("PRETTY_NAME="):
            return line.split("=", 1)[1].strip().strip('"')
    return platform.platform()
