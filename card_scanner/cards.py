"""Strict, offline card index."""

import json
import re
from urllib.parse import urlsplit

type Key = tuple[str, str, str]
HOST = "www.hitstergame.com"
PATH = re.compile(r"/([a-z]{2})/([A-Za-z0-9_-]{1,48})/([0-9]{1,12})")
TRACK = re.compile(r"(spotify://track/[A-Za-z0-9]{22}|library://track/[1-9][0-9]{0,17})")


def parse(value: str) -> Key:
    """Parse an identifier without dereferencing or decoding it."""
    if len(value) > 256 or not value.isascii() or not value.isprintable():
        raise ValueError
    if value.startswith(f"{HOST}/"):
        value = f"https://{value}"
    url = urlsplit(value)
    match = PATH.fullmatch(url.path)
    if (
        not match
        or url.scheme not in {"http", "https"}
        or value != f"{url.scheme}://{HOST}{url.path}"
    ):
        raise ValueError
    return match[1], match[2], match[3]


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate JSON object keys."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def index(raw: str) -> dict[Key, str]:
    """Build the entire index atomically on configuration load."""
    if len(raw) > 1_000_000:
        raise ValueError
    rows = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(rows, list):
        raise TypeError
    result = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.keys() != {"region", "edition", "card", "track"}
            or not all(isinstance(v, str) for v in row.values())
        ):
            raise ValueError
        key = parse("https://www.hitstergame.com/{region}/{edition}/{card}".format_map(row))
        if key in result or not TRACK.fullmatch(row["track"]):
            raise ValueError
        result[key] = row["track"]
    return result
