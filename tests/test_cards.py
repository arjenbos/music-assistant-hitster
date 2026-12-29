"""Synthetic offline mapping cases."""

import json

import pytest

from card_scanner.cards import index, parse

URL = "https://www.hitstergame.com/nl/Demo-01/001"
ROW = {"region": "nl", "edition": "Demo-01", "card": "001", "track": "library://track/8"}


def test_index() -> None:
    """Preserve all three components, including leading zeroes."""
    cards = index(
        json.dumps(
            [ROW, {**ROW, "region": "de"}, {**ROW, "edition": "Demo-1"}, {**ROW, "card": "1"}]
        )
    )
    assert len(cards) == 4
    assert cards[parse(URL)] == ROW["track"]
    assert parse(URL.replace("https", "http")) == ("nl", "Demo-01", "001")
    assert parse(URL.removeprefix("https://")) == parse(URL)
    with pytest.raises(KeyError):
        _ = cards[parse(URL + "1")]


@pytest.mark.parametrize(
    "bad",
    [
        URL + "?",
        URL + "#a",
        URL + "/",
        URL + "0" * 260,
        URL.replace(".com", ".com.evil"),
        URL.removeprefix("https://").replace(".com", ".com.evil"),
        URL.removeprefix("https://") + "?",
        URL.replace(".com", "@example.org"),
        URL.replace("https", "file"),
        URL.replace("nl", "NL"),
        URL.replace("001", "%31"),
        URL.replace("Demo-01", ".."),
        URL + "\n",
        URL.replace("001", "\uff11"),
    ],
)
def test_bad_urls(bad: str) -> None:
    """Reject ambiguous or unsupported identifiers."""
    with pytest.raises(ValueError, match=r"^$"):
        parse(bad)


@pytest.mark.parametrize(
    "raw",
    [
        "{}",
        '[{"card":"1","card":"2"}]',
        json.dumps([ROW, ROW]),
        json.dumps([{**ROW, "track": "spotify://album/abc"}]),
        json.dumps([{**ROW, "card": 1}]),
        "[{}]",
    ],
)
def test_bad_mapping(raw: str) -> None:
    """Reject the entire invalid update."""
    with pytest.raises((TypeError, ValueError)):
        index(raw)
