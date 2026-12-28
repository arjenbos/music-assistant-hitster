# Card Scanner for Music Assistant

Scan a physical HITSTER card with your phone and play its track through Music Assistant. Choose a speaker or group, play the whole song or set a time limit, and use the scanner's pause, restart and stop controls. The scanner keeps the song title and artist off its screen.

Card Scanner is an independent community plugin. Bring your own card-to-track mappings and play from Spotify Premium or the Local files provider you've already set up in Music Assistant.

## Install Card Scanner

Card Scanner is an alpha plugin distributed from this repository. The tested Music Assistant build is **2.12.0.dev2026122803**. Compatibility with other builds, including 2.11, is unverified. Use a separate test machine or VM if you already run Music Assistant.

### Use the pinned test server

On Linux, install Git, [uv](https://docs.astral.sh/uv/) and FFmpeg 8 or newer. The checkout uses Python 3.14 and includes the built scanner, so you only need Node.js if you plan to change the frontend.

```sh
git clone https://github.com/arjenbos/music-assistant-hitster.git
cd music-assistant-hitster
uv sync --locked --python 3.14
./scripts/run.sh
```

Open the setup address printed in the terminal and create a test administrator. In Music Assistant, go to **Settings → Providers**, choose **Add provider**, and select **Card Scanner**. The script loads the plugin from your checkout and stores test server data in `.data/`.

### Use Docker with the Music Assistant nightly

This option uses the development image's repository loader and requires a publicly accessible checkout of the repository on GitHub. Run it on a separate Linux host or VM because the container shares the host's network ports. The nightly image may use a different server version from the tested build.

```sh
docker run --rm --network host \
  -v ma-card-scanner-test:/data \
  -e PROVIDER_REPO=arjenbos/music-assistant-hitster@main \
  ghcr.io/music-assistant/server:dev
```

Open `http://<test-host>:8095`, finish Music Assistant setup, and add **Card Scanner** under **Settings → Providers**. The named volume keeps your test settings between runs. See the [Music Assistant provider installation guide](https://contributors.music-assistant.io/providers/building-a-provider/).

## Play your first card

1. **Check playback in Music Assistant.** Set up a Spotify Premium provider or import tracks with **Local files**. Confirm that you can play a track on the speaker or group you want to use.
2. **Add a card mapping.** In Card Scanner settings, paste a JSON array into **Card mapping (JSON)**. Start with one card using the example below. Choose a default speaker or group and, if you use Spotify, select your Spotify account there too. Save the settings.
3. **Pair your phone.** Choose **Open Card Scanner pairing** in settings or **Card Scanner** in the Music Assistant menu. Open `https://<your-music-assistant-host>/card-scanner` in a separate Safari tab and enter the one-time code within two minutes. Use the same host you use to access Music Assistant.
4. **Scan a card.** Select the speaker, tap **Scan card**, and allow camera access. You can also paste the full card URL under **Enter card manually**. Tap **Scan another card** to scan again.

Cards play automatically by default. Turn off **Play immediately after scanning** if you prefer to press Play yourself. Leave the playback limit at `0` for the whole song or enter a limit between 1 and 3,600 seconds.

### Make a card mapping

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

Replace the example values with your card's path and its track reference. Use one row per card and keep all four values in quotes. Preserve letter case and leading zeroes, and include each card only once. To add more cards, paste the updated array into settings and save again. Keep your mapping file private. The [example mapping file](examples/cards.json) includes both track types.

| Source | What goes in the `track` field |
| --- | --- |
| Spotify Premium | `spotify://track/<id>`, using the 22-character ID after `/track/` in a Spotify share link. Leave out the query string. |
| Local files | `library://track/<id>`, using the numeric Music Assistant library track ID. The track must be available through **Local files**. |

Supported card URLs use `http://www.hitstergame.com/<region>/<edition>/<card>` or the same address with HTTPS. Use a two-letter lowercase region, an edition made of letters, digits, hyphens or underscores, and a card number made of digits. The scanner expects exactly those three path segments, with no trailing slash, query string or fragment. Card Scanner reads the address as an identifier and uses your mapping. A vendor lookup would require permission for automated use, so the current release uses private mappings.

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
| Card Scanner is missing from the provider list | Start Music Assistant with the checkout script or the Docker development image above. Check the startup logs for a provider load error. |
| Safari can't open the camera | Open the scanner in its own tab over trusted HTTPS and check Safari's camera permission. Use manual entry to test the rest of the setup. |
| Pairing code is rejected | Get a fresh code from Music Assistant and enter it within two minutes. |
| The speaker list is empty | Confirm the speaker is available, your account can control it, and it has an active Music Assistant queue. Check group member access if you use a group. |
| A card doesn't play | Compare the card URL with your mapping, especially leading zeroes. Test the exact track on the chosen speaker and confirm your account can use that music source. |

Each successful scan replaces the selected queue and turns off shuffle, repeat and autoplay for it. Music Assistant handles audio playback and may apply its own source-selection rules. If you're avoiding spoilers, keep Music Assistant's Now Playing screen, speaker displays, and your mapping file out of view.

## Development and releases

The real Music Assistant test fixture covers loading, configuration and pairing. Automated playback tests use simulated player and music provider calls. Chromium tests cover QR decoding and manual entry. Physical cards, iPhone Safari, Sonos and live Spotify playback still need hands-on verification.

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
