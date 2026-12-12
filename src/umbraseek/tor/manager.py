"""Tor connection management.

Three modes, in the order the product prefers them:
  * socks: use a Tor SOCKS proxy that is already running (typical for Kali,
    where the tor package runs as a service);
  * tor_binary: launch a Tor binary that the user pointed us at, on a private
    data directory, and stop it when the application exits;
  * auto: probe for socks, then for a bundled/system binary;
  * disabled: no Tor. Onion providers report unavailable instead of failing
    silently, and clearnet providers still work.

The SOCKS port is always used with remote DNS (socks5h semantics), so a .onion
name is never handed to the local resolver.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from ..config.settings import Settings


class TorState(str, Enum):
    NOT_CHECKED = "not_checked"
    DISABLED = "disabled"
    EXTERNAL_OK = "external_ok"
    STARTED = "started"
    START_FAILED = "start_failed"
    UNREACHABLE = "unreachable"


@dataclass
class TorStatus:
    state: TorState
    socks_host: str = "127.0.0.1"
    socks_port: int = 9050
    version: str = ""
    detail: str = ""
    bootstrapped: bool = False

    @property
    def usable(self) -> bool:
        return self.state in (TorState.EXTERNAL_OK, TorState.STARTED)

    @property
    def proxy_url(self) -> str:
        return f"socks5://{self.socks_host}:{self.socks_port}"

    def describe(self) -> str:
        if self.state is TorState.DISABLED:
            return "Tor disabled by configuration"
        if self.state is TorState.EXTERNAL_OK:
            return f"connected to existing Tor SOCKS proxy at {self.socks_host}:{self.socks_port}"
        if self.state is TorState.STARTED:
            return f"Tor started by Umbraseek at {self.socks_host}:{self.socks_port} ({self.version})"
        if self.state is TorState.START_FAILED:
            return f"Tor failed to start: {self.detail}"
        if self.state is TorState.UNREACHABLE:
            return f"no Tor SOCKS proxy at {self.socks_host}:{self.socks_port}"
        return "Tor not checked yet"


def _port_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def find_tor_binary(configured: str = "") -> str:
    """Look for a Tor binary without installing or modifying anything."""
    candidates = []
    if configured:
        candidates.append(configured)
    which = shutil.which("tor")
    if which:
        candidates.append(which)
    # Bundled expert bundle layout, used by the installer when the distro
    # package is unavailable.
    candidates.extend([
        str(Path(__file__).resolve().parents[3] / "vendor" / "tor" / "tor"),
        os.path.expanduser("~/.umbraseek/vendor/tor/tor"),
        "/opt/umbraseek/vendor/tor/tor",
    ])
    for cand in candidates:
        path = Path(cand)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return ""


def tor_version(binary: str) -> str:
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=10)
        first = (out.stdout or out.stderr).splitlines()
        for line in first:
            if line.lower().startswith("tor version"):
                return line.replace("Tor version", "").strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


class TorManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.status = TorStatus(
            state=TorState.NOT_CHECKED,
            socks_host=settings.tor.socks_host,
            socks_port=settings.tor.socks_port,
        )
        self._process: subprocess.Popen | None = None
        self._data_dir: Path | None = None

    async def ensure(self) -> TorStatus:
        mode = self.settings.tor.mode
        if mode == "disabled":
            self.status = TorStatus(TorState.DISABLED, self.settings.tor.socks_host, self.settings.tor.socks_port)
            return self.status
        if await self._probe_external():
            return self.status
        if mode in ("auto", "tor_binary"):
            if await self._start_binary():
                return self.status
        self.status = TorStatus(
            TorState.UNREACHABLE,
            self.settings.tor.socks_host,
            self.settings.tor.socks_port,
            detail="no SOCKS listener and no usable Tor binary",
        )
        return self.status

    async def _probe_external(self) -> bool:
        host, port = self.settings.tor.socks_host, self.settings.tor.socks_port
        if await asyncio.to_thread(_port_open, host, port):
            self.status = TorStatus(TorState.EXTERNAL_OK, host, port, bootstrapped=True)
            return True
        return False

    async def _start_binary(self) -> bool:
        binary = find_tor_binary(self.settings.tor.tor_binary)
        if not binary:
            return False
        base = self.settings.home / "tor"
        data_dir = base / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        self._data_dir = data_dir
        # Pick a free local port if the configured one is occupied by something
        # else, so we never collide with a half-broken daemon.
        port = self.settings.tor.socks_port
        if await asyncio.to_thread(_port_open, "127.0.0.1", port):
            port = await self._free_port()
        torrc = base / "torrc"
        torrc.write_text(
            "SocksPort 127.0.0.1:{port}\n"
            "DataDirectory {data}\n"
            "CookieAuthentication 0\n"
            "ClientOnly 1\n"
            "Log notice file {log}\n".format(port=port, data=str(data_dir), log=str(base / "tor.log")),
            encoding="utf-8",
        )
        env = dict(os.environ)
        # Expert bundles ship their own shared libraries; keep them local to the
        # bundle directory rather than touching the system loader path.
        lib_dir = Path(binary).parent
        if any(lib_dir.glob("lib*.so*")):
            env["LD_LIBRARY_PATH"] = f"{lib_dir}:{env.get('LD_LIBRARY_PATH', '')}".rstrip(":")
        try:
            self._process = subprocess.Popen(
                [binary, "-f", str(torrc)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
            )
        except OSError as exc:
            self.status = TorStatus(TorState.START_FAILED, detail=str(exc))
            return False

        deadline = time.monotonic() + self.settings.tor.startup_timeout
        while time.monotonic() < deadline:
            if await asyncio.to_thread(_port_open, "127.0.0.1", port):
                self.status = TorStatus(
                    TorState.STARTED, "127.0.0.1", port,
                    version=tor_version(binary), bootstrapped=True,
                    detail=f"binary {binary}",
                )
                return True
            if self._process.poll() is not None:
                self.status = TorStatus(TorState.START_FAILED, detail="Tor exited during startup; see tor.log")
                return False
            await asyncio.sleep(0.5)
        self.status = TorStatus(TorState.START_FAILED, detail="Tor did not open its SOCKS port in time")
        return False

    async def _free_port(self) -> int:
        def _find() -> int:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                return int(s.getsockname()[1])

        return await asyncio.to_thread(_find)

    def stop(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
