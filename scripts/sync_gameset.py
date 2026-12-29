"""Verify or regenerate the bundled Spotify card index from the publisher's JSON."""

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "card_scanner" / "gameset.json"
CHECKSUM = ROOT / "scripts" / "gameset.sha256"


def build_bundle(source: bytes) -> bytes:
    """Keep only lookup fields and reject ambiguous publisher identifiers."""
    editions: dict[str, dict[str, str]] = {}
    for edition in json.loads(source)["gamesets"]:
        sku = edition["sku"]
        if not re.fullmatch(r"[a-z0-9_-]{1,48}", sku) or sku in editions:
            msg = "Invalid or duplicate edition in the published mapping."
            raise ValueError(msg)
        cards: dict[str, str] = {}
        for card in edition["gameset_data"]["cards"]:
            number = card["CardNumber"]
            spotify = card["Spotify"]
            if (
                not re.fullmatch(r"[0-9]{1,12}", number)
                or not re.fullmatch(r"[A-Za-z0-9]{22}", spotify)
                or number in cards
            ):
                msg = "Invalid or duplicate card in the published mapping."
                raise ValueError(msg)
            cards[number] = spotify
        if not cards:
            msg = "Empty edition in the published mapping."
            raise ValueError(msg)
        editions[sku] = cards
    if not editions:
        msg = "The published mapping contains no editions."
        raise ValueError(msg)
    lines = [
        f"  {json.dumps(sku)}: {json.dumps(cards, sort_keys=True, separators=(',', ':'))}"
        for sku, cards in sorted(editions.items())
    ]
    return ("{\n" + ",\n".join(lines) + "\n}\n").encode()


def main() -> None:
    """Compare the live source checksum and its generated lookup with the checkout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument(
        "--write", action="store_true", help="Update the bundle and source checksum."
    )
    args = parser.parse_args()
    source = args.source.read_bytes()
    checksum = hashlib.sha256(source).hexdigest() + "\n"
    bundle = build_bundle(source)
    if args.write:
        BUNDLE.write_bytes(bundle)
        CHECKSUM.write_text(checksum, encoding="ascii")
        return
    if CHECKSUM.read_text(encoding="ascii") != checksum:
        raise SystemExit("The published mapping has changed. See the README to refresh it.")
    if BUNDLE.read_bytes() != bundle:
        raise SystemExit("The bundled mapping differs from the verified published file.")


if __name__ == "__main__":
    main()
