# Card Scanner

An independent Music Assistant community plugin for scanning your own physical HITSTER cards. It asks Music Assistant (MA) to play one exact track on an existing speaker or group. It has no affiliation with the game vendor. No game, deck, artwork, commercial mapping database or audio is included.

## Compatibility

| Component | Support |
| --- | --- |
| MA server | Development target [2.12.0.dev2026122803](https://github.com/music-assistant/server/tree/d78a9cec44060c42ffd90612a745706c7c298acd), pinned in the official template lockfile |
| Python | Template requires 3.14 or newer. Tested with CPython 3.14.10 on Linux |
| Older and newer MA builds | Unverified, including 2.11. This plugin depends on provider pages, scope checks, player availability and the server-side queue session API of the pin |
| Browser | Chromium automated tests with a synthetic camera. iPhone Safari over trusted HTTPS is the intended device and still needs hardware testing |
| Audio | Authorized Spotify Premium or the MA Local files provider. No separate Spotify login in the scanner |

The server fixture tests discovery, pairing, settings, reload, HTTP, playback requests with simulated music and player calls, and unload. It cannot certify a physical edition, a real account, group synchronization or sound output.

## Install on an isolated test server

Use a separate VM or Proxmox CT with its own data, network and ports. Keep the production server out of this test. Use Linux, uv, Git, Python 3.14 and FFmpeg 8+ as recommended by the [template](https://github.com/music-assistant/community-provider-template). The fixture ran here with FFmpeg 7.1.5 without rendering audio.

From this repository root run

```sh
uv sync --locked
scripts/run.sh
```

The script uses Python development mode and points MA at this repository with `--dev-providers-dir .`. State stays in `.data/`. Follow the startup URL, create a test administrator and add **Card Scanner** from the available providers. The bundled frontend is ready to serve. No Node process runs on the server.

For a **public** development branch, the [upstream development guide](https://contributors.music-assistant.io/providers/building-a-provider/) also describes a moving nightly image. Only use this example inside a dedicated isolated host after replacing the repository and branch. The nightly may differ from the pin.

```sh
docker run --rm --network host -v ma-card-scanner-test:/data \
  -e PROVIDER_REPO=owner/repository@branch ghcr.io/music-assistant/server:dev
```

## Set up the scanner

1. Configure MA playback first. Verify the test user can play a track on the desired speaker or preconfigured group. Enable Local files and scan the library, or authorize a [Spotify Premium source](https://www.music-assistant.io/music-providers/spotify/) in MA.
2. Open Card Scanner settings. Choose a default available speaker and the specific Spotify account if used. Names are displayed and instance IDs are stored. Paste the entire private mapping array into **Card mapping (JSON)**. Enable immediate playback or require a tap on Play. The time limit is 0 for a full track or 1–3600 seconds. Save and allow MA to reload the plugin.
3. Choose **Open Card Scanner pairing** in settings or **Card Scanner** in the MA menu. The signed-in page gives you a single-use code for two minutes. Open `https://<your-ma-host>/card-scanner` in a separate Safari tab and enter the code. Bookmark only that plain address. MA's provider page has a sandboxed opaque origin, so the camera needs this separate top-level page.
4. Select the speaker and tap **Scan card**. Allow camera access, center the code or use **Enter card manually**. Frames stay in the browser. The scanner closes the camera after a decode, on pause and on leaving the page. Tap **Scan another card** to rearm it, even for the same card. Restart plays the current scanner item from the beginning.

### Private mapping

Copy [examples/cards.json](examples/cards.json) to an ignored `cards.json` in the repository root. Replace the synthetic values with your own identifiers. MA stores the pasted JSON in provider settings. File changes require pasting and saving again.

```json
[{"region":"nl","edition":"Demo-01","card":"001","track":"library://track/42"}]
```

This example matches `https://www.hitstergame.com/nl/Demo-01/001`. The [community report](https://github.com/team-spotube/spotube/issues/2258) describes a three-part HTTP format. This adapter accepts literal lowercase http or https, the exact host www.hitstergame.com and exactly three path segments. Region is two lowercase ASCII letters, edition is 1–48 ASCII letters, digits, underscores or hyphens, and card is 1–12 digits. Preserve zeroes and case. No query, fragment, extra slash, port, escaped characters or two-segment editions. A URL is only an identifier, never fetched. Verify the format against your cards.

The array may contain up to one million characters. Each row has exactly the four string fields shown. Duplicate fields or card keys invalidate the update. Use a positive MA library track ID of at most 18 digits with an available Local files mapping, or `spotify://track/` followed by the exact 22 alphanumeric characters from the Spotify track ID. Albums, playlists, file paths and arbitrary links are rejected. The index is built on load and needs no online refresh. Remote mapping is disabled because permission for automated use and redistribution of the reported vendor database has not been established.

### HTTPS and security

Restrict the MA web port and reverse proxy to trusted devices on your private network. The plugin registers the static page and API on MA's existing web listener. They inherit its network exposure. Serve MA at the host root, including its provider pages, API and WebSocket paths. For example, adapt this Caddy site to your private DNS and actual MA web port.

```caddyfile
music.home.arpa {
    tls internal
    reverse_proxy ma-test:8095
}
```

Trust the issuing CA on the phone, enable full certificate trust if using your own CA, and allow Safari camera permission. Preserve Authorization headers and request bodies. Avoid caching or logging credentials, provider page URLs or POST bodies. Do not expose the site to the public internet.

The signed-in user must have library read, player read/control and queue read/control scopes, plus access to the page, selected source, speaker, queue owner and group members. Guests are refused. MA resolves the user again on each authenticated request. Pairing grants a scanner-only bearer session held in tab memory for up to two hours. Pairing again as that user revokes the old session. Reloading the plugin clears all sessions. Closing the tab discards its key. MA logout alone does not revoke a scanner key. No ambient cookies authenticate scanner requests. The server accepts uncompressed JSON up to 1024 bytes with a known length and limits all clients together to 240 requests and 20 pairing attempts per minute.

## Playback and troubleshooting

- Each successful scan replaces the active MA queue with one track, with shuffle, repeat, radio and autoplay disabled. This changes those queue settings. The plugin does not set volume or edit groups. Avoid selecting a shared group unless every listener expects playback.
- The plugin looks up the chosen Spotify instance or checks a local file through its provider. It does no title search. MA retains final stream selection and can use its own alternative-source logic. For strict source isolation, use a test account with access only to the intended source. A playback failure after MA accepts a replacement cannot restore the old queue.
- Lookups time out after 15 seconds. The latest accepted lookup wins per queue. Controls and time limits check the scanner's queue item and MA playback session. A change of owner, source access or session can prevent a timed stop. Timing counts confirmed playing intervals in quarter-second steps and excludes pauses. Network and speaker latency affect accuracy.
- **No speakers** — check player availability, audio protocol, group membership and user filters. A player on an external source may have no active MA queue. Select its MA queue first. Reconnect after changing devices or access.
- **Check card, source and speaker** — compare the exact printed URL with your JSON. Verify the provider instance, subscription, local file, library ID and user access. Test the reference privately in MA. For unexpected failures, the provider log records only the exception class. A pairing error requires a fresh code. For throttling, wait a minute.
- The scanner omits track metadata. MA Now Playing, speaker displays, other apps, private mapping settings and MA diagnostics can reveal it. Avoid showing them to participants.

## Verification and releases

Use Node 24 for frontend work. The TypeScript build bundles ZXing locally. The browser library is MIT licensed and the decoder uses Apache-2.0. No runtime CDN is needed.

```sh
uv sync --locked
uv run ruff check --no-fix .
uv run ruff format --check .
uv run mypy
uv run codespell
uv run pytest -q
cd frontend
npm ci
npm run check
npm run build
npx playwright install chromium
npm test
```

Set CHROMIUM_PATH to an installed Chromium executable to skip the browser download. Commit the rebuilt card_scanner/index.html with frontend changes. For hardware acceptance, pair over HTTPS on an iPhone, scan two known cards in succession on a test Sonos speaker and group, and confirm only the second continues. Check pause, resume, restart, stop, manual entry and a rejected unknown card while playing. Start another track in MA before a timer expires and confirm it continues. Check the scanner for spoilers throughout.

Before publishing, verify the owner, support link, domain availability, release channel and [catalog rules](https://github.com/music-assistant/.github/blob/main/COMMUNITY_CATALOG_RULES.md). No card_scanner conflict appeared in the checked server or catalog. Follow the [registry instructions](https://github.com/music-assistant/community-catalog) for a public open-source repository, CI catalog checks, a published non-prerelease semantic version tag and submission. MA takes the release version from the tag. The manifest declares alpha stage. No catalog approval or production installation is implied. To update the development pin use `uv run python scripts/server_pin.py VERSION`, then `uv lock` and rerun all checks.
