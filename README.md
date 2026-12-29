# Card Scanner for Music Assistant

Scan a physical HITSTER card with your phone and play its track through Music Assistant. Choose a speaker or group, play the whole song or set a time limit, and use the scanner's pause, restart and stop controls. The scanner keeps the song title and artist off its screen.

Card Scanner is an independent community plugin. It includes a Spotify mapping for supported cards. You can also add optional overrides for tracks in your Music Assistant library.

## Test locally with Docker Compose

With Docker running, start the test server from the repository root.

```sh
docker compose up -d --pull always
```

Open [Music Assistant](http://localhost:8095) and create a test administrator. Open **Settings → Marketplace**, search for **Card Scanner**, and select **Add**. Compose makes the plugin from your checkout available in the Marketplace and saves test settings in a dedicated Docker volume.

Compose uses the official `latest` tag, which tracks stable releases. The Python test environment pins the stable release in `pyproject.toml` and `uv.lock` for reproducible checks.

| Task | Command |
| --- | --- |
| Follow server logs | `docker compose logs -f` |
| Reload the plugin after edits | `docker compose restart` |
| Stop the server and keep test settings | `docker compose down` |

The Compose setup binds to localhost for desktop browser testing. Use **Enter card manually** to try a card URL from your desktop. For Sonos discovery, use a separate Linux test host or VM with host networking. For phone camera access, follow the HTTPS setup below.

## Play your first card

1. **Check playback in Music Assistant.** Set up a Spotify Premium provider and confirm that it can play a track on your chosen speaker or group. To use **Local files** for a card, add an override as described below.
2. **Configure Card Scanner.** Choose a default speaker or group. Select a Spotify account if you have multiple accessible accounts. Leave **Card mapping overrides (JSON)** empty to use the bundled mapping.
3. **Pair the scanner.** Choose **Card Scanner** in the Music Assistant menu to get a one-time code. Open `/card-scanner` in a separate browser tab on the same address you use for Music Assistant and enter the code within two minutes. With Compose, use [the local scanner](http://localhost:8095/card-scanner).
4. **Scan a card.** Select the speaker, tap **Scan card**, and allow camera access. You can also paste the full card URL under **Enter card manually**. Tap **Scan another card** to scan again.

Cards play automatically by default. Turn off **Play immediately after scanning** if you prefer to press Play yourself. Leave the playback limit at `0` for the whole song or enter a limit between 1 and 3,600 seconds.

### Override an individual card

For a card with the example URL `https://www.hitstergame.com/nl/Demo-01/001`, the path gives you the region `nl`, the edition `Demo-01`, and the card number `001`.

```json
[
  {
    "region": "nl",
    "edition": "Demo-01",
    "card": "001",
    "track": "library://track/42"
  }
]
```

Replace the example values with your card's path and track reference, then paste the array into **Card mapping overrides (JSON)**. Use one row per card, keep all four values in quotes, and preserve letter case and leading zeroes. The [example mapping file](examples/cards.json) includes both track types.

| Source | What goes in the `track` field |
| --- | --- |
| Spotify Premium | `spotify://track/<id>`, using the 22-character ID after `/track/` in a Spotify share link. Leave out the query string. |
| Local files | `library://track/<id>`, using the numeric Music Assistant library track ID. The track must be available through **Local files**. |

Supported card URLs use `www.hitstergame.com/<region>/<edition>/<card>`, with or without an HTTP or HTTPS prefix. Use a two-letter lowercase region, an edition made of letters, digits, hyphens or underscores, and a card number made of digits. The scanner expects exactly those three path segments, with no trailing slash, query string or fragment. An override matches all three components. The bundled mapping looks up the card number within the publisher's globally unique edition ID.

## Enable the phone camera

Safari requires HTTPS with a certificate your phone trusts. If you already access Music Assistant through trusted HTTPS, use that address and append `/card-scanner`. On plain HTTP, use manual entry on a trusted network while testing.

For a private Caddy setup, point your local DNS name at Caddy and proxy Music Assistant at the root of the site. Replace the upstream address and port with your Music Assistant server.

```caddyfile
music.home.arpa {
    tls internal
    reverse_proxy ma-test:8095
}
```

Install and trust Caddy's issuing CA on the phone for this example. Keep the site on your private network. Use a signed-in Music Assistant account that can read the library and control the chosen player and queue. Group playback also requires access to the group members. Keep pairing codes private. Scanner sessions last up to two hours. Pairing again replaces the previous session for that account.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| Card Scanner is missing from the Marketplace | Run `docker compose up -d --pull always`, then check `docker compose logs music-assistant` for a provider load error. |
| Safari can't open the camera | Open the scanner in its own tab over trusted HTTPS and check Safari's camera permission. Use manual entry to test the rest of the setup. |
| Pairing code is rejected | Get a fresh code from Music Assistant and enter it within two minutes. |
| The speaker list is empty | Confirm the speaker is available, your account can control it, and it has an active Music Assistant queue. Check group member access if you use a group. |
| A card doesn't play | Check the message on the scanner. Run `docker compose logs -f music-assistant` and look for `Scan failed during` to identify the failed step and exception type without revealing the track. |

Each successful scan replaces the selected queue and turns off shuffle, repeat and autoplay for it. Music Assistant handles audio playback and may apply its own source-selection rules. If you're avoiding spoilers, keep Music Assistant's Now Playing screen, speaker displays, and your mapping file out of view.

## Development and releases

The backend tests cover provider loading, configuration, pairing and simulated playback. Chromium tests cover QR decoding and manual entry.

```sh
uv sync --locked
uv run ruff check --no-fix .
uv run ruff format --check .
uv run mypy
uv run codespell
uv run pytest -q
```

Use Node.js 24 to rebuild and test the frontend.

```sh
cd frontend
npm ci
npm run check
npm run build
npx playwright install chromium
npm test
```

Include the rebuilt `card_scanner/index.html` with frontend changes. For a release, run CI, publish a semantic version tag as a GitHub Release, and follow the Music Assistant community catalog submission process. Catalog listing requires a public open-source repository and passing checks. [Community catalog requirements](https://github.com/music-assistant/community-catalog#for-provider-maintainers)

### Refresh the bundled mapping

CI checks the published file's SHA-256 against the recorded source checksum and regenerates the index to verify the bundled copy. When the publisher updates the file, run the following from the repository root and include the updated index and checksum in the same change.

```sh
source_file="$(mktemp)"
curl --fail --silent --show-error --max-time 30 --max-filesize 10000000 \
  --output "$source_file" \
  https://hitster.jumboplay.com/hitster-assets/gameset_database.json &&
  python3 scripts/sync_gameset.py "$source_file" --write
rm -f "$source_file"
```
