import base64
import hashlib
import os

import pytest

from umbraseek.verification.onion import (
    OnionStatus,
    _b32decode,
    _b32encode,
    build_address,
    checksum_for,
    extract_candidates,
    extract_valid_onions,
    normalize_host,
    validate,
)


def test_v3_round_trip_random_keys():
    for _ in range(50):
        key = os.urandom(32)
        addr = build_address(key)
        check = validate(addr)
        assert check.is_valid, check.detail
        assert len(addr) == 62  # 56 + ".onion"


def test_checksum_matches_reference_vector():
    # A fixed key makes this a regression test rather than a tautology.
    key = bytes(range(32))
    expected_checksum = hashlib.sha3_256(b".onion checksum" + key + b"\x03").digest()[:2]
    assert checksum_for(key) == expected_checksum
    addr = build_address(key)
    blob = _b32decode(addr[:-6])
    assert blob[32:34] == expected_checksum
    assert blob[34] == 3


def test_known_real_addresses_validate():
    for addr in (
        "duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion",
        "2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion",
        "juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion",
    ):
        assert validate(addr).is_valid, addr


@pytest.mark.parametrize("addr,status", [
    ("abc.onion", OnionStatus.INVALID_LENGTH),
    ("expyuzz4wqqyqhjn.onion", OnionStatus.V2_DEPRECATED),
    ("example.com", OnionStatus.NOT_ONION),
    ("", OnionStatus.NOT_ONION),
    ("a" * 56 + ".onion", OnionStatus.BAD_VERSION),
    ("!" * 56 + ".onion", OnionStatus.INVALID_CHARSET),
])
def test_rejections(addr, status):
    assert validate(addr).status is status


def test_tampered_checksum_is_detected():
    addr = build_address(os.urandom(32))
    # Flip one base32 character inside the checksum region (positions 52-53).
    idx = 52
    replacement = "b" if addr[idx] != "b" else "c"
    tampered = addr[:idx] + replacement + addr[idx + 1:]
    result = validate(tampered)
    assert not result.is_valid
    assert result.status in (OnionStatus.CHECKSUM_MISMATCH, OnionStatus.INVALID_LENGTH)


def test_wrong_version_byte_rejected():
    key = os.urandom(32)
    blob = key + checksum_for(key, 4) + bytes([4])
    addr = _b32encode(blob) + ".onion"
    result = validate(addr)
    assert result.status is OnionStatus.BAD_VERSION


def test_uppercase_and_scheme_are_normalized():
    addr = build_address(os.urandom(32))
    assert validate("HTTP://" + addr.upper() + "/path?x=1").is_valid


def test_normalize_host_variants():
    addr = "duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion"
    assert normalize_host(f"http://{addr}/search") == addr
    assert normalize_host(f"{addr.upper()}/x") == addr
    assert normalize_host(f"http://{addr}:80/") == addr


def test_extraction_from_text():
    good = build_address(os.urandom(32))
    text = f"see http://{good}/page and http://abc.onion/ and {good}"
    candidates = extract_candidates(text)
    assert good in candidates
    valid = extract_valid_onions(text)
    assert valid == [good]


def test_base32_rejects_bad_chars():
    with pytest.raises(ValueError):
        _b32decode("188888")


def test_all_v3_addresses_have_version_and_checksum_layout():
    for _ in range(10):
        addr = build_address(os.urandom(32))
        blob = _b32decode(addr[:-6])
        assert len(blob) == 35
        assert blob[34] == 3
        assert blob[32:34] == checksum_for(blob[:32])
