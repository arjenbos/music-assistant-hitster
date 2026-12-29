"""Playback tests using synthetic MA objects."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from music_assistant_models.auth import User
from music_assistant_models.enums import QueueOption, RepeatMode
from music_assistant_models.media_items import ProviderMapping, Track

from card_scanner.access import authorize
from card_scanner.playback import Playback, resolve, targets
from music_assistant.controllers.webserver.helpers.auth_middleware import user_auth_context
from music_assistant.models.music_provider import MusicProvider

ITEM = "a" * 22
REF = "spotify://track/" + ITEM
USER = User("u", "scanner", "user")


@pytest.fixture
def mass() -> MagicMock:
    """Isolate all playback operations."""
    return audio_fixture()


def audio_fixture() -> MagicMock:
    """Give the selected speaker a group queue and two distinct accounts."""
    server = MagicMock()
    player = server.players.get_player.return_value
    player.player_id = "speaker"
    player.state.name = "Room"
    server.players.all_players.return_value = [player]
    queues = server.player_queues
    q = queues.get_active_queue.return_value
    q.queue_id = "group-queue"
    q.state = "playing"
    q.active = True
    q.current_item = None
    queues.get_item.side_effect = lambda *_: q.current_item

    def load(**kwargs: object) -> None:
        media = kwargs["media"]
        assert isinstance(media, Track)
        q.current_item = MagicMock(uri=media.uri)
        queues.queue_data.return_value.session_id = "session"

    queues.play_media = AsyncMock(side_effect=load)
    for name in ("set_repeat", "stop", "play", "pause", "play_index"):
        setattr(queues, name, AsyncMock())
    server.webserver.auth.get_user = AsyncMock(return_value=USER)
    server.create_task = asyncio.create_task
    sources = []
    for pid in ("first", "second"):
        provider = MagicMock(spec=MusicProvider)
        provider.instance_id = pid
        provider.domain = "spotify"
        provider.available = True
        provider.get_track = AsyncMock(
            return_value=Track(
                item_id=ITEM,
                provider="spotify",
                name="Hidden",
                provider_mappings={
                    ProviderMapping(item_id=ITEM, provider_domain="spotify", provider_instance=pid)
                },
            )
        )
        sources.append(provider)
    server.get_providers_for_user.return_value = sources
    return server


async def test_exact(mass: MagicMock) -> None:
    """Resolve the selected account and reject mismatches before queue changes."""
    first, second = mass.get_providers_for_user.return_value
    assert (await resolve(mass, REF, "second")).item_id == ITEM
    first.get_track.assert_not_awaited()
    player = Playback(mass)
    for bad in (object(), first.get_track.return_value, None):
        second.get_track.return_value = bad
        with pytest.raises(ValueError, match="Track unavailable from the selected music source"):
            await player.run("speaker", "scan", 0, REF, "second")
    first.available = False
    with pytest.raises(ValueError, match="Check the Spotify account"):
        await player.run("speaker", "scan", 0, REF, "first")
    mass.player_queues.play_media.assert_not_awaited()
    mass.player_queues.stop.assert_not_awaited()


async def test_default_spotify_account(mass: MagicMock) -> None:
    """Choose one accessible account when no account is configured."""
    first, second = mass.get_providers_for_user.return_value
    with pytest.raises(ValueError, match="Check the Spotify account"):
        await resolve(mass, REF, "")
    first.available = False
    assert (await resolve(mass, REF, "")).item_id == ITEM
    first.get_track.assert_not_awaited()
    second.get_track.assert_awaited_once()
    with pytest.raises(ValueError, match="Check the Spotify account"):
        await resolve(mass, REF, "first")


async def test_local(mass: MagicMock) -> None:
    """Only permit an accessible local mapping."""
    first = mass.get_providers_for_user.return_value[0]
    first.domain = "filesystem_local"
    track = Track(
        item_id="42",
        provider="library",
        name="Hidden",
        provider_mappings={
            ProviderMapping(item_id="file", provider_domain=first.domain, provider_instance="first")
        },
    )
    first.get_track.return_value = Track(
        item_id="file", provider="first", name="Hidden", provider_mappings=track.provider_mappings
    )
    mass.music.tracks.get_library_item = AsyncMock(return_value=track)
    assert (await resolve(mass, "library://track/42", "")).item_id == "42"
    first.available = False
    with pytest.raises(ValueError, match=r"^$"):
        await resolve(mass, "library://track/42", "")


async def test_latest_and_controls(mass: MagicMock) -> None:
    """An old lookup cannot overwrite a later scan, even for the same card."""
    p = Playback(mass)
    queues = mass.player_queues
    gate = asyncio.Event()
    first = mass.get_providers_for_user.return_value[0]

    async def delayed(_: str) -> Track:
        await gate.wait()
        track = first.get_track.return_value
        assert isinstance(track, Track)
        return track

    first.get_track.side_effect = delayed
    old = asyncio.create_task(p.run("speaker", "scan", 0, REF, "first"))
    await asyncio.sleep(0)
    await p.run("speaker", "scan", 0, REF, "second")
    gate.set()
    assert await old == "superseded"
    queues.play_media.assert_awaited_once()
    args = queues.play_media.call_args.kwargs
    assert args["queue_id"] == "group-queue"
    assert args["option"] == QueueOption.REPLACE
    assert not args["radio_mode"]
    assert "start_from_beginning" not in args
    assert "start_position" not in args
    queues.set_repeat.assert_awaited_once_with("group-queue", RepeatMode.OFF)
    queues.set_autoplay.assert_called_once_with("group-queue", autoplay_enabled=False)
    await p.run("speaker", "scan", 0, REF, "second")
    assert queues.play_media.await_count == 2
    for cmd in ("pause", "resume", "restart", "stop"):
        await p.run("speaker", cmd, 0)
    queues.stop.assert_awaited_once()
    queues.play_index.assert_awaited_once()
    await p.close()


async def test_timer(mass: MagicMock) -> None:
    """A later playback session is never stopped by an expired timer."""
    p = Playback(mass)
    queues = mass.player_queues
    with user_auth_context(USER):
        await p.run("speaker", "scan", 1, REF, "second")
        queues.queue_data.return_value.session_id = "external"
        await asyncio.sleep(0.35)
        queues.stop.assert_not_awaited()
        await p.run("speaker", "scan", 1, REF, "second")
        await asyncio.sleep(1.2)
        queues.stop.assert_awaited_once()
        await p.run("speaker", "scan", 30, REF, "second")
        task = p.sessions["group-queue"].timer
        await p.close()
        assert task
        assert task.cancelled()


def test_access(mass: MagicMock) -> None:
    """Guests and restricted players cannot be used."""
    with pytest.raises(PermissionError):
        authorize(User("g", "visitor", "guest"))
    with user_auth_context(User("u", "restricted", "user", player_filter=["other"])):
        assert targets(mass) == {}
