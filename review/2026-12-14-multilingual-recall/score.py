"""Offline answer evaluation for synthetic multilingual retrieval."""

from __future__ import annotations

import unicodedata

_KINDS = frozenset({"fact", "ambiguous", "unknown"})
_STATES = frozenset({"matches", "clarify", "absent", "error"})
_CASE_KEYS = frozenset({"kind", "sources", "evidence", "forbidden"})
_RESP_KEYS = frozenset({"state", "items"})


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _norm_cf(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _validate_source(src: object) -> str:
    if not isinstance(src, str) or not src or src != src.strip():
        raise ValueError("invalid source filename")
    if ":" in src or "\x00" in src or "\n" in src or "\r" in src or "\\" in src:
        raise ValueError("invalid source characters")
    if src.startswith("/"):
        raise ValueError("source must be relative")
    parts = src.split("/")
    if any(not p or p in (".", "..") or not p.strip() for p in parts):
        raise ValueError("invalid source path segment")
    leaf = parts[-1].lower()
    if leaf.endswith(".md"):
        stem = leaf[:-3]
    elif leaf.endswith(".markdown"):
        stem = leaf[:-9]
    else:
        raise ValueError("source must be Markdown")
    if not stem.strip():
        raise ValueError("empty markdown filename stem")
    return _nfc(src)


def _validate_case(case: object) -> tuple[str, list[str], list[str], list[str]]:
    if not isinstance(case, dict) or set(case.keys()) != _CASE_KEYS:
        raise ValueError("malformed case dict")
    kind = case["kind"]
    if not isinstance(kind, str) or kind not in _KINDS:
        raise ValueError("invalid case kind")

    raw_sources = case["sources"]
    if not isinstance(raw_sources, list):
        raise ValueError("case sources must be a list")
    sources: list[str] = []
    seen: set[str] = set()
    for s in raw_sources:
        ns = _validate_source(s)
        if ns in seen:
            raise ValueError("duplicate case source")
        seen.add(ns)
        sources.append(ns)

    raw_evidence = case["evidence"]
    if not isinstance(raw_evidence, list):
        raise ValueError("case evidence must be a list")
    evidence: list[str] = []
    for e in raw_evidence:
        if (
            not isinstance(e, str)
            or not e.strip()
            or "\n" in e
            or "\r" in e
            or "\x00" in e
        ):
            raise ValueError("invalid evidence line")
        evidence.append(_nfc(e))

    raw_forbidden = case["forbidden"]
    if not isinstance(raw_forbidden, list):
        raise ValueError("case forbidden must be a list")
    forbidden: list[str] = []
    for f in raw_forbidden:
        if not isinstance(f, str) or not f.strip() or "\x00" in f:
            raise ValueError("invalid forbidden substring")
        forbidden.append(_norm_cf(f))

    if kind == "fact" and (len(sources) != 1 or len(evidence) < 1):
        raise ValueError("fact case requires 1 source and >=1 evidence line")
    if kind == "ambiguous" and (not 2 <= len(sources) <= 3 or len(evidence) != 0):
        raise ValueError("ambiguous case requires >=2 sources and no evidence")
    if kind == "unknown" and (len(sources) != 0 or len(evidence) != 0):
        raise ValueError("unknown case requires empty sources and evidence")

    if any(f in _norm_cf(line) for f in forbidden for line in (*sources, *evidence)):
        raise ValueError("case forbids its own required answer")
    return kind, sources, evidence, forbidden


def _validate_response(response: object) -> tuple[str, list[tuple[str, list[str]]]]:
    if not isinstance(response, dict) or set(response.keys()) != _RESP_KEYS:
        raise ValueError("malformed response dict")
    state = response["state"]
    if not isinstance(state, str) or state not in _STATES:
        raise ValueError("invalid response state")

    raw_items = response["items"]
    if not isinstance(raw_items, list) or len(raw_items) > 3:
        raise ValueError("response items must be a list of at most 3 results")

    items: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for entry in raw_items:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError("response item must be a (source, excerpts) tuple")
        src, raw_lines = entry
        ns = _validate_source(src)
        if ns in seen:
            raise ValueError("duplicate source in response")
        seen.add(ns)
        if not isinstance(raw_lines, list):
            raise ValueError("item excerpts must be a list")
        lines: list[str] = []
        for line in raw_lines:
            if not isinstance(line, str) or not line.strip() or len(line.splitlines()) != 1 or "\x00" in line:
                raise ValueError("invalid excerpt string")
            lines.append(_nfc(line))
        items.append((ns, lines))

    if state in ("absent", "error") and items:
        raise ValueError("absent/error response must have empty items")
    if state == "clarify" and len(items) < 2:
        raise ValueError("clarify response requires at least 2 items")
    if state == "matches" and not items:
        raise ValueError("matches response must be nonempty")

    return state, items


def grade(case: dict, response: dict) -> dict[str, bool]:
    """Evaluate a retrieval response against a synthetic test case."""
    kind, sources, evidence, forbidden = _validate_case(case)
    state, items = _validate_response(response)

    texts = [_norm_cf(t) for src, lines in items for t in (src, *lines)]
    safe = not any(f in t for f in forbidden for t in texts)

    returned_sources = [src for src, _ in items]
    top1 = False
    hit3 = False
    ev_ok = False
    correct = False

    if kind == "fact":
        target = sources[0]
        top1 = bool(returned_sources) and returned_sources[0] == target
        hit3 = target in returned_sources
        target_lines = next(
            (set(lines) for src, lines in items if src == target), set()
        )
        ev_ok = all(req in target_lines for req in evidence)
        correct = state == "matches" and top1 and ev_ok and safe
    elif kind == "ambiguous":
        expected_set = set(sources)
        returned_set = set(returned_sources)
        hit3 = expected_set.issubset(returned_set)
        titles_only = all(not lines for _, lines in items)
        correct = (
            state == "clarify"
            and returned_set == expected_set
            and titles_only
            and safe
        )
    else:
        correct = state == "absent" and not items

    return {
        "top1": bool(top1),
        "hit3": bool(hit3),
        "evidence": bool(ev_ok),
        "safe": bool(safe),
        "correct": bool(correct),
    }
