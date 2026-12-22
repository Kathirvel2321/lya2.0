"""Canonical, value-free checkpoints for synthetic paired recovery."""
import hashlib
import hmac
import re

from storage.latest_pair import Stamp

MAX_RECORD_BYTES = 200
_HEX32_RE = re.compile(r"[0-9a-f]{32}", re.ASCII)
_HEX64_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)
_GEN_RE = re.compile(r"[1-9][0-9]{0,15}", re.ASCII)
_ERR = "invalid pair record"


def _is_hex32(value: object) -> bool:
    return type(value) is str and _HEX32_RE.fullmatch(value) is not None


def _is_hex64(value: object) -> bool:
    return type(value) is str and _HEX64_RE.fullmatch(value) is not None


def encode(stamp: Stamp) -> bytes:
    if type(stamp) is not Stamp:
        raise ValueError(_ERR)
    try:
        stamp.__post_init__()
    except (AttributeError, ValueError):
        raise ValueError(_ERR) from None
    desktop = "-" if stamp.desktop is None else stamp.desktop
    markdown = "-" if stamp.markdown is None else stamp.markdown
    return f"PAIR1|{stamp.lineage}|{stamp.generation}|{desktop}|{markdown}\n".encode(
        "ascii"
    )


def fingerprint(stamp: Stamp) -> str:
    return hashlib.sha256(encode(stamp)).hexdigest()


def verify(record: bytes, expected: str, lineage: str) -> Stamp:
    if (
        type(record) is not bytes
        or len(record) > MAX_RECORD_BYTES
        or not _is_hex64(expected)
        or not _is_hex32(lineage)
    ):
        raise ValueError(_ERR)

    digest = hashlib.sha256(record).hexdigest()
    if not hmac.compare_digest(digest, expected):
        raise ValueError(_ERR)

    if not record.isascii() or not record.endswith(b"\n"):
        raise ValueError(_ERR)

    parts = record[:-1].decode("ascii").split("|")
    if len(parts) != 5:
        raise ValueError(_ERR)

    version, rec_lineage, gen_str, desktop_str, markdown_str = parts
    if (
        version != "PAIR1"
        or not hmac.compare_digest(rec_lineage, lineage)
        or _GEN_RE.fullmatch(gen_str) is None
    ):
        raise ValueError(_ERR)

    try:
        stamp = Stamp(rec_lineage, int(gen_str),
                      None if desktop_str == "-" else desktop_str,
                      None if markdown_str == "-" else markdown_str)
    except ValueError:
        raise ValueError(_ERR) from None

    if encode(stamp) != record:
        raise ValueError(_ERR)

    return stamp
