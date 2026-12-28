"""Card Scanner community plugin."""

from __future__ import annotations

import asyncio
import json
import secrets
from collections import deque
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from aiohttp import web
from music_assistant_models.config_entries import ConfigActionResult, ConfigEntry, ConfigValueOption
from music_assistant_models.enums import ConfigEntryType as Kind

from music_assistant.controllers.webserver.helpers.auth_middleware import (
    get_current_user,
    user_auth_context,
)
from music_assistant.models.plugin import PluginProvider

from .access import authorize
from .cards import index, parse, unique
from .playback import Playback, sources, targets

if TYPE_CHECKING:
    from music_assistant_models.config_entries import ProviderConfig
    from music_assistant_models.provider import ProviderManifest

    from music_assistant.mass import MusicAssistant
    from music_assistant.models import ProviderInstanceType


async def setup(
    mass: MusicAssistant, manifest: ProviderManifest, config: ProviderConfig
) -> ProviderInstanceType:
    """Create one scanner per server."""
    return Scanner(mass, manifest, config, set())


class Scanner(PluginProvider):
    """Use MA's sandboxed provider page to pair a camera-capable tab."""

    async def get_config_entries(self) -> tuple[ConfigEntry, ...]:
        """Offer current speakers and accounts by instance."""
        return (
            ConfigEntry(key="open", type=Kind.ACTION, action="open", required=False),
            ConfigEntry(
                key="player",
                type=Kind.STRING,
                required=False,
                options=[
                    ConfigValueOption(pid, name) for pid, (name, _) in targets(self.mass).items()
                ],
            ),
            ConfigEntry(
                key="spotify",
                type=Kind.STRING,
                required=False,
                options=[
                    ConfigValueOption(pid, p.name)
                    for pid, p in sources(self.mass).items()
                    if p.domain == "spotify"
                ],
            ),
            ConfigEntry(key="cards", type=Kind.STRING, default_value="[]", format="multiline"),
            ConfigEntry(key="auto", type=Kind.BOOLEAN, default_value=True),
            ConfigEntry(key="seconds", type=Kind.INTEGER, default_value=0, range=(0, 3600)),
        )

    async def handle_config_action(self, action: str) -> ConfigActionResult:
        """Open the authenticated provider page."""
        if action != "open":
            raise ValueError
        return ConfigActionResult(open_page="pair")

    async def update_config(self, config: ProviderConfig, changed_keys: set[str]) -> None:
        """MA stores before calling this hook. Restore the last valid index on error."""
        if "values/cards" in changed_keys:
            raw = config.get_value("cards", "[]")
            try:
                await asyncio.to_thread(index, str(raw))
            except ValueError, TypeError, RecursionError:
                self.mass.config.set_raw_provider_config_value(
                    self.instance_id, "cards", self.config.get_value("cards", "[]")
                )
                raise ValueError(
                    "Invalid card mapping. Check fields, track format and duplicates."
                ) from None
        await super().update_config(config, changed_keys)

    async def handle_async_init(self) -> None:
        """Validate all private configuration before exposing routes."""
        self.playback = Playback(self.mass)
        try:
            self.cards = await asyncio.to_thread(index, self.get_config_value("cards", "[]"))
        except ValueError, TypeError, RecursionError:
            raise ValueError(
                "Invalid card mapping. Check fields, track format and duplicates."
            ) from None
        self.codes: dict[str, tuple[str, float]] = {}
        self.sessions: dict[str, tuple[str, float]] = {}
        self.requests: deque[float] = deque()
        self.attempts: deque[float] = deque()
        register = self.mass.webserver.register_dynamic_route
        self.routes = [
            register("/card-scanner", self.page, "GET"),
            register("/card-scanner/api", self.api, "POST"),
        ]

    async def unload(self, is_removed: bool = False) -> None:  # noqa: FBT001, FBT002
        """Revoke pairings and release route registrations."""
        for remove in getattr(self, "routes", []):
            remove()
        if hasattr(self, "playback"):
            self.sessions = {}
            self.codes = {}
            await self.playback.close()

    async def handle_page_request(self, request: web.Request, path: str) -> web.Response:
        """Issue a one-use code only from a signed-in MA page."""
        if path not in {"", "pair"} or request.method != "GET":
            return web.Response(status=404)
        try:
            user = authorize(get_current_user())
        except PermissionError:
            return web.Response(status=403)
        code = secrets.token_hex(5)
        self.codes = {
            k: v for k, v in self.codes.items() if v[1] > monotonic() and v[0] != user.user_id
        }
        self.codes[code] = (user.user_id, monotonic() + 120)
        return web.Response(
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
            text=f"""<!doctype html><meta name="viewport" content="width=device-width"><title>Card Scanner</title>
        <main style="font:18px system-ui;padding:2rem;color:#c6f7df;background:#163b38;border-radius:20px">
        <h1>Pair scanner</h1>Open <b>/card-scanner</b> at your Music Assistant HTTPS address in Safari. Enter this code within two minutes.
        <p style="font: bold 2rem monospace">{code}</p>Keep this code private. Reopen this page for a new code.</main>""",
        )

    async def page(self, request: web.Request) -> web.StreamResponse:
        """Serve the local bundle without data or credentials."""
        return web.FileResponse(
            Path(__file__).with_name("index.html"),
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; media-src blob:; frame-ancestors 'none'; base-uri 'none'",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
            },
        )

    @staticmethod
    def limit(events: deque[float], maximum: int) -> None:
        """Cap aggregate work, including failed pairing attempts."""
        now = monotonic()
        while events and events[0] < now - 60:
            events.popleft()
        if len(events) >= maximum:
            raise web.HTTPTooManyRequests
        events.append(now)

    async def api(self, request: web.Request) -> web.Response:
        """Return a fixed error vocabulary, never upstream exceptions."""
        self.limit(self.requests, 240)
        if (
            request.content_type != "application/json"
            or not 0 < (request.content_length or 0) <= 1024
            or request.headers.get("Content-Encoding")
        ):
            return web.Response(status=400)
        try:
            data = json.loads(await request.read(), object_pairs_hook=unique)
            if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
                return web.Response(status=400)
            result = await self.dispatch(request, data)
        except PermissionError:
            return web.json_response({"status": "Pair again or check access"}, status=403)
        except KeyError, ValueError, RecursionError:
            return web.json_response({"status": "Check card, source and speaker"}, status=400)
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Scanner request failed (%s)", type(exc).__name__)
            return web.json_response({"status": "Playback unavailable"}, status=503)
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    async def dispatch(self, request: web.Request, data: dict[str, str]) -> dict[str, object]:
        """Resolve session to a fresh MA user on every call."""
        action = data["action"]
        if action == "pair":
            self.limit(self.attempts, 20)
            uid, expiry = self.codes.pop(data["code"], ("", 0))
        else:
            token = request.headers.get("Authorization", "")
            uid, expiry = self.sessions.get(token, ("", 0))
        if monotonic() >= expiry or self.playback.closed:
            raise PermissionError
        user = authorize(await self.mass.webserver.auth.get_user(uid))
        with user_auth_context(user):
            if action == "pair":
                self.sessions = {
                    k: v for k, v in self.sessions.items() if v[1] > monotonic() and v[0] != uid
                }
                key = secrets.token_urlsafe(32)
                self.sessions["Bearer " + key] = (uid, monotonic() + 7200)
                return {"token": key}
            if action == "players":
                return {
                    "players": {k: v[0] for k, v in targets(self.mass).items()},
                    "default": self.get_config_value("player", ""),
                    "auto": self.get_config_value("auto", default=True),
                    "configured": bool(self.cards),
                }
            if action not in {"scan", "status", "restart", "pause", "resume", "stop"}:
                raise ValueError
            ref = self.cards[parse(data["url"])] if action == "scan" else ""
            return {
                "status": await self.playback.run(
                    data["player"],
                    action,
                    self.get_config_value("seconds", 0),
                    ref,
                    self.get_config_value("spotify", ""),
                )
            }
