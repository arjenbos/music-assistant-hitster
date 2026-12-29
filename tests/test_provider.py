"""Real server bootstrap."""

from __future__ import annotations

import asyncio
import json
import re
from typing import TYPE_CHECKING, Any, cast

import pytest
from music_assistant_models.enums import ProviderTier
from music_assistant_models.helpers import get_global_cache_value, set_global_cache_values

from music_assistant.controllers.webserver.helpers.auth_middleware import user_auth_context
from music_assistant.mass import MusicAssistant
from music_assistant.models.plugin import PluginProvider
from tests import DOMAIN
from tests.test_playback import REF, audio_fixture

if TYPE_CHECKING:
    from card_scanner import Scanner


async def test_provider_loads(mass: MusicAssistant) -> None:
    """Discover, configure and remove the native plugin."""
    manifest = mass.get_provider_manifest(DOMAIN)
    assert manifest.tier == ProviderTier.COMMUNITY
    assert manifest.page
    step = await mass.config.setup_provider(DOMAIN)
    assert step.result
    plugin = mass.get_provider(step.result["instance_id"])
    assert isinstance(plugin, PluginProvider)
    assert len(await plugin.get_config_entries()) == 5
    check_bundled_mapping(cast("Scanner", plugin))
    with pytest.raises(ValueError, match="Invalid card mapping"):
        await mass.config.save_provider_config(DOMAIN, {"cards": "[{}]"}, plugin.instance_id)
    assert mass.config.get_raw_provider_config_value(plugin.instance_id, "cards") == "[]"
    await mass.config.save_provider_config(
        DOMAIN,
        {
            "cards": json.dumps([{"region": "nl", "edition": "Demo", "card": "001", "track": REF}]),
            "spotify": "second",
        },
        plugin.instance_id,
    )
    async with asyncio.timeout(10):
        while (  # noqa: ASYNC110 - wait for MA to replace the instance
            (fresh := mass.get_provider(plugin.instance_id)) is plugin
            or not fresh
            or not fresh.initialized.is_set()
        ):
            await asyncio.sleep(0.1)
    client = mass.http_session_no_ssl
    root = mass.webserver.internal_base_url
    api = root + "/card-scanner/api"
    async with client.get(root + "/card-scanner") as response:
        assert response.status == 200
        assert "getUserMedia" in await response.text()
    async with client.post(api, json={"action": "players"}) as response:
        assert response.status == 403
    async with client.post(api, json={"action": "players", "url": "x" * 1025}) as response:
        assert response.status == 400
    headers = await pair_scanner(mass, plugin.instance_id)
    async with client.post(api, json={"action": "players"}, headers=headers) as response:
        assert (await response.json()).keys() == {"players", "auto", "default", "configured"}
    async with client.post(
        api, json={"action": "scan", "player": "missing", "url": "unsafe"}, headers=headers
    ) as response:
        assert response.status == 400
        assert await response.json() == {"status": "Unsupported card QR code"}
    available = get_global_cache_value("available_providers")
    try:
        await set_global_cache_values({"available_providers": {*available, "first", "second"}})
        await exercise_playback(fresh, mass, headers)
    finally:
        await set_global_cache_values({"available_providers": available})
    await mass.unload_provider(plugin.instance_id)
    async with client.post(api, json={"action": "players"}, headers=headers) as response:
        assert response.status != 200


def check_bundled_mapping(scanner: Scanner) -> None:
    """Resolve a synthetic bundled entry before adding any custom mapping."""
    assert scanner.bundled_cards
    scanner.bundled_cards["synthetic"] = {"001": "Z" * 22}
    url = "https://www.hitstergame.com/nl/synthetic/001"
    assert scanner.card_reference(url) == f"spotify://track/{'Z' * 22}"
    with pytest.raises(KeyError):
        scanner.card_reference(url.replace("/001", "/1"))


async def exercise_playback(plugin: Any, mass: MusicAssistant, headers: dict[str, str]) -> None:
    """Keep actual HTTP, MA auth, settings and orchestration. Substitute speakers and accounts."""
    audio = audio_fixture()
    plugin.playback.mass = audio
    api = mass.webserver.internal_base_url + "/card-scanner/api"
    scan = {"action": "scan", "player": "speaker", "url": "https://www.hitstergame.com/nl/Demo/001"}
    async with mass.http_session_no_ssl.post(api, json=scan, headers=headers) as response:
        assert await response.json() == {"status": "starting"}
    audio.player_queues.play_media.assert_awaited_once()
    audio.get_providers_for_user.return_value[1].get_track.side_effect = RuntimeError("Hidden")
    async with mass.http_session_no_ssl.post(api, json=scan, headers=headers) as response:
        assert response.status == 503
        assert await response.json() == {
            "status": "Track unavailable from the selected music source"
        }
    audio.player_queues.play_media.assert_awaited_once()
    audio.get_providers_for_user.return_value[1].get_track.side_effect = None
    audio.player_queues.play_media.side_effect = RuntimeError("Hidden")
    async with mass.http_session_no_ssl.post(api, json=scan, headers=headers) as response:
        assert response.status == 503
        assert await response.json() == {
            "status": "Music Assistant could not start playback on this speaker"
        }


async def pair_scanner(mass: MusicAssistant, instance: str) -> dict[str, str]:
    """Pair from the official page and prove the code cannot be reused."""
    client = mass.http_session_no_ssl
    root = mass.webserver.internal_base_url
    api = root + "/card-scanner/api"
    user = await mass.webserver.auth.create_user("testscanner")
    with user_auth_context(user):
        address = mass.open_provider_page(instance)
    async with client.get(root + "/" + address) as response:
        assert response.status == 200
        code = re.findall(r">([0-9a-f]{10})<", await response.text())[0]
    pair = {"action": "pair", "code": code}
    async with client.post(api, json=pair) as response:
        assert response.status == 200
        headers = {"Authorization": "Bearer " + (await response.json())["token"]}
    async with client.post(api, json=pair) as response:
        assert response.status == 403
    return headers
