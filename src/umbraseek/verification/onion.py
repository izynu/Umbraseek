"""Tor v3 onion address validation.

Implements the checksum described in rend-spec-v3:
    checksum = SHA3-256(".onion checksum" || pubkey || version)[:2]
and the base32 (RFC 4648, no padding) encoding of
    pubkey(32) || checksum(2) || version(1)  -> 56 characters

Version 2 addresses are rejected explicitly: the v2 hidden service
protocol was removed from Tor in 0.4.6.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import Enum

BASE32_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"
ONION_SUFFIX = ".onion"
V3_LENGTH = 56
V2_LENGTH = 16
CHECKSUM_PREFIX = b".onion checksum"
V3_VERSION_BYTE = 3


class OnionStatus(str, Enum):
    VALID = "valid"
    NOT_ONION = "not_onion"
    INVALID_LENGTH = "invalid_length"
    INVALID_CHARSET = "invalid_charset"
    BAD_VERSION = "bad_version"
    CHECKSUM_MISMATCH = "checksum_mismatch"
    V2_DEPRECATED = "v2_deprecated"


@dataclass(frozen=True)
class OnionCheck:
    status: OnionStatus
    hostname: str = ""
    detail: str = ""
    is_valid: bool = False

    @property
    def label(self) -> str:
        return {
            OnionStatus.VALID: "Address Valid",
            OnionStatus.CHECKSUM_MISMATCH: "Checksum Failure",
            OnionStatus.V2_DEPRECATED: "V2 Address (Deprecated)",
            OnionStatus.INVALID_LENGTH: "Address Invalid",
            OnionStatus.INVALID_CHARSET: "Address Invalid",
            OnionStatus.BAD_VERSION: "Address Invalid",
            OnionStatus.NOT_ONION: "Address Invalid",
        }[self.status]


_CHARSET_RE = re.compile(r"^[a-z2-7]+$")


def _b32decode(data: str) -> bytes:
    """Strict RFC 4648 base32 decode without padding.

    Python's base64 module rejects unpadded input, so decode manually to keep
    the error surface explicit and avoid relying on lenient parsers.
    """
    bits = 0
    value = 0
    out = bytearray()
    for ch in data:
        idx = BASE32_ALPHABET.find(ch)
        if idx < 0:
            raise ValueError(f"invalid base32 character: {ch!r}")
        value = (value << 5) | idx
        bits += 5
        if bits >= 8:
            bits -= 8
            out.append((value >> bits) & 0xFF)
    if bits and (value & ((1 << bits) - 1)):
        raise ValueError("non-zero trailing bits in base32 payload")
    return bytes(out)


def _b32encode(raw: bytes) -> str:
    bits = 0
    value = 0
    out = []
    for byte in raw:
        value = (value << 8) | byte
        bits += 8
        while bits >= 5:
            bits -= 5
            out.append(BASE32_ALPHABET[(value >> bits) & 31])
    if bits:
        out.append(BASE32_ALPHABET[(value << (5 - bits)) & 31])
    return "".join(out)


def checksum_for(pubkey: bytes, version: int = V3_VERSION_BYTE) -> bytes:
    if len(pubkey) != 32:
        raise ValueError("ed25519 public key must be 32 bytes")
    return hashlib.sha3_256(CHECKSUM_PREFIX + pubkey + bytes([version])).digest()[:2]


def build_address(pubkey: bytes, version: int = V3_VERSION_BYTE) -> str:
    """Construct a v3 address from a 32 byte ed25519 public key."""
    blob = pubkey + checksum_for(pubkey, version) + bytes([version])
    return _b32encode(blob) + ONION_SUFFIX


def normalize_host(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("http://"):
        host = host[7:]
    elif host.startswith("https://"):
        host = host[8:]
    host = host.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if host.startswith("["):
        return host
    if ":" in host and not host.endswith(ONION_SUFFIX):
        host = host.rsplit(":", 1)[0]
    if host.endswith(ONION_SUFFIX) is False and ONION_SUFFIX in host:
        host = host.split(ONION_SUFFIX, 1)[0] + ONION_SUFFIX
    return host


def validate(address: str) -> OnionCheck:
    """Validate a .onion hostname, returning a classified result."""
    host = normalize_host(address)
    if not host:
        return OnionCheck(OnionStatus.NOT_ONION, host, "empty host")
    if not host.endswith(ONION_SUFFIX):
        return OnionCheck(OnionStatus.NOT_ONION, host, "host does not end in .onion")
    label = host[: -len(ONION_SUFFIX)]
    if label.startswith("."):
        return OnionCheck(OnionStatus.NOT_ONION, host, "malformed label")
    if len(label) == V2_LENGTH:
        return OnionCheck(
            OnionStatus.V2_DEPRECATED,
            host,
            "16 character v2 addresses were removed from Tor in 0.4.6",
        )
    if len(label) != V3_LENGTH:
        return OnionCheck(
            OnionStatus.INVALID_LENGTH,
            host,
            f"v3 addresses are {V3_LENGTH} characters, got {len(label)}",
        )
    if not _CHARSET_RE.match(label):
        return OnionCheck(
            OnionStatus.INVALID_CHARSET,
            host,
            "labels may only contain lowercase a-z and 2-7 for base32",
        )
    try:
        blob = _b32decode(label)
    except ValueError as exc:
        return OnionCheck(OnionStatus.INVALID_CHARSET, host, str(exc))
    if len(blob) != 35:
        return OnionCheck(OnionStatus.INVALID_LENGTH, host, "decoded payload is not 35 bytes")
    pubkey = blob[:32]
    provided = blob[32:34]
    version = blob[34]
    if version != V3_VERSION_BYTE:
        return OnionCheck(
            OnionStatus.BAD_VERSION,
            host,
            f"version byte is {version}, expected {V3_VERSION_BYTE}",
        )
    if checksum_for(pubkey, version) != provided:
        return OnionCheck(OnionStatus.CHECKSUM_MISMATCH, host, "SHA3-256 checksum does not match")
    return OnionCheck(OnionStatus.VALID, host, "valid v3 address", True)


def is_valid(address: str) -> bool:
    return validate(address).is_valid


@dataclass
class Extraction:
    onions: list[str] = field(default_factory=list)
    rejected: list[OnionCheck] = field(default_factory=list)


def extract_candidates(text: str) -> list[str]:
    return re.findall(r"(?:[a-z2-7]{16}|[a-z2-7]{56})\.onion", text.lower())


def extract_valid_onions(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for cand in extract_candidates(text):
        if validate(cand).is_valid:
            seen.setdefault(cand, None)
    return list(seen)
