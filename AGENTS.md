# AGENTS.md — Music Assistant Card Scanner

## Mission

Build a native Music Assistant community plugin that lets a user scan QR codes on their physical HITSTER cards and initiate playback of the corresponding track on a selected Music Assistant player or speaker group.

The plugin is a playback companion for the user's existing physical cards and authorized music sources, not a recreation of the HITSTER application or game. Do not reproduce its branding, artwork, cards, rules, game screens, or bundled music.

The primary target is a self-hosted Music Assistant server running in Docker on Proxmox, controlled from an iPhone and playing to existing Sonos speakers. Do not assume the user's IP addresses, player IDs, provider instance IDs, credentials, or exact server version.

## Working rules

- Inspect the repository, existing instructions, dependencies, and git status before editing. Preserve existing work.
- If the repository is empty, bootstrap it using the current official Music Assistant community-provider template.
- Prefer a native `PluginProvider` over a standalone service, music provider, Home Assistant integration, or fork of Music Assistant.
- Target Music Assistant 2.11 or later initially; verify the exact supported server and Python versions against the current template and server code. Pin a compatible development revision and document the support matrix.
- Verify APIs against the matching upstream source code and tests. Do not invent interfaces or assume that examples from older MA versions still work.
- Implement complete, tested functionality rather than scaffolding, mock-only UI, or unimplemented placeholders. Explain any external dependency that prevents an end-to-end test.
- Use small, coherent changes. Do not add unnecessary dependencies, broad refactors, or unrelated features.
- Never commit secrets, local configuration, production data, provider tokens, or proprietary assets.
- Do not install on, restart, or change the user's live Music Assistant server without explicit permission. Use isolated test data and a development server.

## Authoritative references

Read these before implementing; prefer the current code and version-specific documentation over this brief where they disagree.

- Provider architecture: https://contributors.music-assistant.io/providers/
- Community provider development: https://contributors.music-assistant.io/providers/building-a-provider/
- Official template: https://github.com/music-assistant/community-provider-template
- Server source: https://github.com/music-assistant/server
- Community catalog and admission rules: https://github.com/music-assistant/community-catalog
- Music Assistant API: https://www.music-assistant.io/api/
- API contributor guide: https://contributors.music-assistant.io/api/
- Existing music quiz plugin (architectural reference only): https://www.music-assistant.io/plugins/music-quiz/
- Spotify provider: https://www.music-assistant.io/music-providers/spotify/
- Community discussion of card URL mapping: https://github.com/team-spotube/spotube/issues/2258

## Architecture

```text
iPhone / mobile browser over HTTPS
    -> QR scanner web interface
    -> authenticated plugin endpoint
    -> validate and normalize card identifier
    -> card-to-track metadata resolver
    -> resolve playable Music Assistant track
    -> replace selected player queue and start playback
    -> return generic playback state (no spoilers)
```

All audio playback is owned by Music Assistant and its existing configured providers. The plugin does not stream, download, extract, proxy, synthesize, or store songs itself. Do not bypass subscription requirements or access controls.

### Backend

- Python, following the official provider template and project conventions.
- Use the Music Assistant lifecycle and configuration APIs for setup, unload, settings, and logging.
- Use MA facilities for HTTP sessions, storage/cache and background task management when available.
- Follow the upstream pattern for registering and removing web routes and serving bundled frontend assets. Inspect an existing plugin that provides a web interface.
- Do not modify the core Music Assistant server or frontend to make the MVP work.
- Store plugin settings and cached metadata outside the installed provider directory, using the supported storage or cache APIs.
- Keep QR parsing, mapping/resolution, playback orchestration, HTTP/UI handlers, and persistence independently testable.
- Use async I/O and avoid blocking the server event loop.

### Frontend

- Mobile-first, responsive web interface with TypeScript and minimal dependencies. Use a simple build setup; add a framework only if warranted.
- Compile and package browser assets with the provider. No CDN dependencies at runtime.
- Use the rear-facing camera with `getUserMedia`; use a maintained QR decoding library that works on iOS Safari. Do not rely solely on the browser BarcodeDetector API.
- Support manual input of a QR URL when a camera is unavailable or permission is denied.
- Support HTTPS behind an existing reverse proxy, including Caddy. Document secure-context requirements, permissions and reverse-proxy assumptions.
- Request camera permission only from a user action. Stop camera tracks when leaving the scanner or when scanning is paused.
- Do not send camera frames outside the browser or store them.
- Use a visually distinct, neutral interface with an original icon. No official HITSTER logos, artwork, or styling.

## Functional requirements — MVP

### 1. Configuration and setup

- Provider name: Card Scanner (working name).
- Provider domain: `card_scanner` (verify uniqueness against the registry before publishing).
- Select a default available Music Assistant player or speaker group using stable IDs, with human-readable names.
- Select an authorized configured Spotify provider instance where applicable. Respect the requesting user's access to that provider and player.
- Configure automatic playback after a successful scan (default: enabled).
- Configure optional playback duration in seconds (default: full track).
- Provide a clear way to open the scanner UI from the plugin configuration using the supported MA web/link mechanism.
- Validate settings and provide actionable errors if no supported player or provider is available.

### 2. Card parsing and mapping

Existing physical cards are reported to use identifiers embedded in URLs such as:

```text
https://www.hitstergame.com/nl/<edition-id>/<card-number>
```

This format is illustrative, not a verified contract for every edition. Treat region, edition and card number as separate components; preserve leading zeroes where significant.

A publicly documented metadata endpoint has been reported at:

```text
https://hitster.jumboplay.com/hitster-assets/gameset_database.json
```

Before enabling any integration with that endpoint:
- Verify its current availability, schema, supported editions, access terms and permission for the intended automated use.
- Do not assume it is a supported API or that public accessibility permits redistribution.
- If use is permitted, fetch only the necessary track-identification metadata using documented/allowed means. Do not retrieve song audio, cover art, lyrics, game artwork, or card designs.
- Do not bundle, publish, or commit a proprietary mapping database. If access or permitted use cannot be established, keep the remote resolver disabled and support a user-supplied mapping of their own cards to playable Music Assistant track references.
- Use synthetic identifiers and fixtures for automated tests.

Implementation:
- Validate input length, scheme, hostname and identifier format using parsed URLs, not substring matching.
- Allow only verified card URL formats. Never request arbitrary scanned URLs, follow arbitrary redirects or act as a generic URL proxy.
- Normalize only where verified safe; avoid collisions between countries, editions and card numbers.
- Cache permitted mapping data with a configurable refresh policy; use timeouts and bounded retries. Prefer the last valid data over an invalid refresh.
- Handle malformed cards, unknown editions, missing cards, incomplete data, and an unavailable data source without interrupting existing playback.
- Provide an original, simple user-supplied mapping format (e.g. JSON containing region, edition, card identifier, and authorized track reference), with documented schema and validation.
- User-supplied mappings must work without the remote metadata source.

### 3. Track resolution

- Initially support exact track references using the user's configured Spotify or local Music Assistant library.
- Resolve the reference using current MA APIs and the correct accessible provider instance. Do not assume a provider domain uniquely identifies an instance.
- Validate that the result is a playable track, not a playlist, album or radio station.
- Do not silently substitute a different artist, recording, live version, or remaster based on a fuzzy title match.
- If the exact track cannot be played, show a generic failure on the scanner and provide a non-spoiling diagnostic path for the administrator.
- Do not require a separate Spotify OAuth flow, developer credentials or Spotify client when the existing authorized Music Assistant provider can resolve and play the track.

### 4. Player control

Use the current Music Assistant player/queue APIs for playback, pause/resume, stop and restart. Illustrative internal call (verify function signatures and imports against the pinned server version):

```python
await self.mass.player_queues.play_media(
    queue_id=queue_id,
    media=track_uri,
    option=QueueOption.REPLACE,
    radio_mode=False,
)
```

The public command is documented as `player_queues/play_media`. Determine the actual active queue for the selected player or group through MA APIs.

- Show available authorized players and supported speaker groups; no hardcoded Sonos IDs.
- Every successful new scan replaces the selected queue and starts the intended track, not a random track, with no radio/endless mix continuation.
- Preserve the user's configured player volume. Do not force a volume level or modify speaker groups without explicit user action.
- Do not replace the current queue until the selected card and track are resolved successfully.
- Debounce repeated scans while the same QR code remains visible. Allow an intentional rescan/replay.
- Serialize or otherwise make competing scan requests safe per target. Latest accepted scan wins; stale asynchronous results must not replace newer playback.
- If optional playback timing is enabled, start timing at confirmed playback, cancel stale timers, and stop only the plugin-owned playback session, never a later track started by another app/user.
- A failed scan, unavailable speaker or unknown card must never stop unrelated playback.

### 5. Scanner UX and spoiler protection

The primary screen should contain only useful controls:

- Camera preview and scan target.
- Player/group selector.
- Clear generic status: ready, scanning, resolving, starting, playing, paused, stopped, or error.
- Play/pause, stop, and restart buttons.
- Manual URL entry fallback.
- Option to scan another card.

Never show artist, song title, release year, album artwork, streaming link, lyrics, or the resolved track ID in the scanner UI, guest-facing response payloads, notifications or ordinary logs. Do not reveal those fields through error text.

Music Assistant's regular Now Playing view, speaker displays, other connected apps, and privileged server diagnostics may reveal song metadata. Do not claim that the plugin hides metadata system-wide. Document this limitation and avoid attempting to suppress MA's global metadata via unsupported hooks.

### 6. Security and reliability

- Reuse established MA authentication and authorization mechanisms for plugin endpoints whenever supported. If an independent session mechanism is necessary, follow upstream secure patterns and document it.
- Require authorized requests for player enumeration and playback actions; do not expose an unauthenticated remote playback controller.
- Keep long-lived tokens server-side. Never embed credentials or admin tokens in browser bundles, URLs, local storage, or logs.
- Validate player/provider access on each state-changing request. Use appropriate CSRF protection for cookie-authenticated requests.
- Bound request body sizes, rate-limit abusive clients, reject malformed or ambiguous identifiers, and avoid arbitrary outbound requests (SSRF).
- Avoid exposing scanner endpoints publicly by default. Local trusted network access via HTTPS is the expected deployment.
- Ensure route, timer, task and resource cleanup on provider unload and server shutdown.
- Keep error feedback useful without exposing secrets or track spoilers.

## Suggested repository structure

Use the official community-provider template layout when it differs from this suggestion.

```text
provider/
  manifest.json
  __init__.py
  provider.py
  card_parser.py
  mapping.py
  playback.py
  web_routes.py
  icon.svg
  web/                 # bundled production frontend
frontend/
  src/
  tests/
  package.json
tests/
  fixtures/            # synthetic data only
  test_card_parser.py
  test_mapping.py
  test_playback.py
  test_web_routes.py
pyproject.toml
README.md
AGENTS.md
```

Use a plain JSON provider manifest, correct provider type `plugin`, version metadata, configuration strings and supported requirements according to the current upstream template. Use a provider-specific support URL when publishing.

## Implementation phases

1. **Discovery and compatibility:** inspect upstream template, provider lifecycle, web routing, authorization, track resolution, queue APIs and community admission rules. Verify mapping source or select user-supplied mapping as the default. Record verified versions and remaining uncertainties in the README.
2. **Provider skeleton:** installable plugin, configuration, lifecycle, original icon, frontend route and clean unload.
3. **Card resolution:** strict parser, user-supplied mappings, optional permitted external metadata resolver, cache, synthetic tests.
4. **Playback:** exact track lookup, player discovery, queue replacement, pause/resume, restart, stop, and scan concurrency handling.
5. **Scanner UI:** mobile camera, iOS-compatible QR decoder, manual entry, fallback errors and spoiler-safe API responses.
6. **Integration and packaging:** verify actual provider loading inside a pinned MA development server; package assets, run checks, document installation, test-device workflow and release process.

## Testing expectations

Use the official template tooling (normally uv, pytest, Ruff, type checking and template-specific checks). Use the frontend's documented TypeScript checks, lint, test runner and production build. Configure a reproducible CI workflow.

Unit tests must cover:
- Valid and invalid card URL formats; leading zeroes; separate regions and editions; lookalike domains; oversized inputs.
- User-supplied mapping schema, lookup, missing identifiers and duplicate conflicts.
- If enabled, external metadata success, timeout, malformed schema, stale cache and failed refresh.
- Exact track resolution, provider instance selection, unavailable tracks and non-track rejection.
- Correct player/group queue selection and replace semantics, no radio continuation.
- Duplicate scans, simultaneous requests, intentional repeats, timeout cancellation and unload.
- Failed resolutions leave existing playback untouched.
- Authentication/authorization, unsafe inputs, and spoiler-free response/error payloads.

Integration tests:
- Boot a real compatible Music Assistant development server using the provider template test fixture.
- Verify manifest, plugin discovery, configuration, setup and unload.
- Test the web routes and playback orchestration with synthetic fixtures and mocked authorized music-provider calls, or an explicitly authorized test library.
- Verify frontend assets are served and the production bundle works without a CDN.
- Verify UI loading, manual entry, permissions denied, repeated scans, and controls using browser automation where feasible.

Manual acceptance on a separate test environment:
- iPhone Safari over HTTPS: grant permission and scan a physical card.
- Correct track begins on the chosen available Sonos speaker or group through MA.
- Scan another card while playing; only the second track should continue.
- Verify play/pause, restart and stop.
- Verify an unknown card leaves playback untouched and shows a useful generic error.
- Verify no song details appear on the scanner.
- Verify the fallback manual URL flow.
- Test real services and speakers only with the user's authorization; report untested hardware behavior honestly.

## Installation and delivery

Support Music Assistant's official community-provider development workflow. In an isolated test environment, the current documentation shows a command resembling:

```bash
docker run --rm --network host \
  -v ma-card-scanner-test:/data \
  -e PROVIDER_REPO=owner/repository@branch \
  ghcr.io/music-assistant/server:dev
```

Verify the current upstream instructions before use. The repository-fetch workflow may require a public GitHub repository and nightly server; do not publish or push without instruction. For private/local development use the template's documented local provider folder and dev mode.

Do not run a second host-network MA server on the same host as the production server unless network/port isolation is explicitly configured. Prefer a separate VM or Proxmox CT for testing; use a dedicated test volume.

README must include:
- Project purpose, scope, original identity and independence from the card game vendor.
- Supported Music Assistant versions and limitations.
- Prerequisites, local development and testing instructions.
- Configuration and the mobile scanner URL/access workflow.
- Mapping setup, supported card URL formats and example synthetic mapping file.
- HTTPS/reverse proxy guidance for iPhone camera access.
- Spotify provider requirements and local music support.
- Troubleshooting, spoiler limitations, security considerations, and release instructions.
- Community catalog eligibility and any unresolved permission/dependency limitations.

## Out of scope for initial release

- Full game implementation, digital replicas of card decks, official game branding or assets, scoreboards and timeline gameplay.
- DRM circumvention, audio downloading, or a new streaming backend.
- Mandatory Home Assistant integration or additional Docker service.
- Automatic alternative-provider fuzzy matching (possible later feature; prefer verified ISRC/exact metadata).
- Guest/public scanner access, Bluetooth scanner hardware, NFC and native mobile apps.

## Definition of done

The plugin can be loaded on the documented compatible Music Assistant development server, configured from within MA, and used from a browser to resolve a supported physical card identifier and play the corresponding authorized track on the selected MA player. It includes a working user-supplied mapping option, mobile scanner UI, playback controls, spoiler-safe responses, error handling, security checks, repeat-scan handling, and automated tests.

Before declaring completion:
- Run the applicable backend checks, frontend checks/build, and integration tests.
- Review packaging against the community-provider template.
- Inspect git diff and ensure no generated secrets, proprietary data or unrelated files are included.
- Summarize actual changes, commands run, results, unresolved compatibility or permission questions, and any tests that require the user's hardware or authorized accounts.
- Never claim a successful end-to-end test, Marketplace approval or production installation unless it actually occurred.
