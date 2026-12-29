"""Exact provider resolution and queue-scoped playback."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from copy import copy
from dataclasses import dataclass, field
from time import monotonic
from typing import TYPE_CHECKING

from music_assistant_models.enums import QueueOption, RepeatMode
from music_assistant_models.media_items import Track

from music_assistant.controllers.webserver.helpers.auth_middleware import (
    get_current_user,
    has_player_access,
    user_auth_context,
)
from music_assistant.models.music_provider import MusicProvider

from .access import authorize

if TYPE_CHECKING:
    from music_assistant_models.player_queue import PlayerQueue

    from music_assistant.mass import MusicAssistant


class ScanError(ValueError):
    """A spoiler-safe failure at a known step in a scan."""

    def __init__(self, stage: str, message: str, status: int = 400) -> None:
        """Store the fixed diagnostic and its HTTP status."""
        super().__init__(message)
        self.stage = stage
        self.status = status


def sources(mass: MusicAssistant) -> dict[str, MusicProvider]:
    """Only loaded music sources visible to the caller."""
    return {
        p.instance_id: p
        for p in mass.get_providers_for_user(get_current_user())
        if isinstance(p, MusicProvider) and p.available
    }


async def resolve(mass: MusicAssistant, ref: str, spotify: str) -> Track:
    """Resolve to a single available mapping without mutating cached tracks."""
    kind, item = ref.split("://track/")
    allowed = sources(mass)
    if kind == "spotify":
        accounts = {
            pid: provider for pid, provider in allowed.items() if provider.domain == "spotify"
        }
        if not spotify and len(accounts) == 1:
            spotify = next(iter(accounts))
        if spotify not in accounts:
            raise ScanError(
                "source selection", "Check the Spotify account in Card Scanner settings"
            )
        track = await accounts[spotify].get_track(item)
    else:
        track = await mass.music.tracks.get_library_item(item)
    if not isinstance(track, Track) or track.item_id != item or not track.available:
        raise ValueError
    mappings = {
        m
        for m in track.provider_mappings
        if m.available
        and m.provider_instance in allowed
        and (
            (kind == "spotify" and m.provider_instance == spotify and m.item_id == item)
            or (kind == "library" and m.provider_domain == "filesystem_local")
        )
    }
    if not mappings:
        raise ValueError

    mapping = min(mappings, key=lambda m: (m.provider_instance, m.item_id))
    if kind == "library":
        local = await allowed[mapping.provider_instance].get_track(mapping.item_id)
        if not isinstance(local, Track) or not local.available or local.item_id != mapping.item_id:
            raise ValueError
    exact = copy(track)
    exact.provider_mappings = {mapping}
    return exact


def targets(mass: MusicAssistant) -> dict[str, tuple[str, PlayerQueue]]:
    """Check selected endpoint, actual queue owner and group members."""
    result = {}
    user = get_current_user()
    queues = mass.player_queues
    for player in mass.players.all_players(return_unavailable=False):
        if not player.available_for_playback:
            continue
        queue = queues.get_active_queue(player.player_id)
        if not queue or not queue.available:
            continue
        owner = mass.players.get_player(queue.queue_id)
        if (
            owner
            and owner.available_for_playback
            and all(
                has_player_access(user, pid)
                for pid in (
                    player.player_id,
                    owner.player_id,
                    *owner.group_members,
                    *owner.static_group_members,
                )
            )
        ):
            result[player.player_id] = (player.state.name, queue)
    return result


@dataclass
class Session:
    """One serialized writer and one playback deadline per queue."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    serial: int = 0
    item: str = ""
    timer: asyncio.Task[None] | None = None
    source: str = ""
    playback_id: str | None = None
    starting_until: float = 0

    def status(self, q: PlayerQueue) -> str:
        """Allow time for a speaker to acknowledge a new stream."""
        if q.active and q.state in {"playing", "paused"}:
            self.starting_until = 0
            return str(q.state)
        return "starting" if monotonic() < self.starting_until else "stopped"

    def cancel(self) -> None:
        """Invalidate the previous deadline."""
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def owns(self, q: PlayerQueue) -> bool:
        """Reject external replacements, including another copy of this song."""
        return bool(self.item and q.current_item and self.item == q.current_item.queue_item_id)


class Playback:
    """Protect the commit step while lookups can finish out of order."""

    def __init__(self, mass: MusicAssistant) -> None:
        """Start with no owned items."""
        self.mass = mass
        self.sessions: dict[str, Session] = defaultdict(Session)
        self.closed = False

    async def close(self) -> None:
        """Drain timers and outstanding queue writes."""
        self.closed = True
        for session in list(self.sessions.values()):
            async with session.lock:
                task = session.timer
                session.cancel()
                if task:
                    await asyncio.gather(task, return_exceptions=True)

    def current(self, s: Session, q: PlayerQueue) -> bool:
        """Also reject an external replay of the same queue item."""
        return (
            s.owns(q)
            and s.playback_id is not None
            and self.mass.player_queues.queue_data(q.queue_id).session_id == s.playback_id
        )

    async def run(
        self, pid: str, action: str, seconds: int, ref: str = "", spotify: str = ""
    ) -> str:
        """Commit only if the target and source are still authorized."""
        target = targets(self.mass).get(pid)
        if target is None:
            raise ScanError("speaker selection", "Choose an available speaker in Card Scanner")
        _, q = target
        qid = q.queue_id
        s = self.sessions[qid]
        if action == "status":
            if not self.current(s, q):
                return "stopped"
            return s.status(q)
        s.serial += 1
        epoch = s.serial
        track = None
        if action == "scan":
            try:
                async with asyncio.timeout(15):
                    track = await resolve(self.mass, ref, spotify)
            except ScanError:
                raise
            except Exception as exc:
                raise ScanError(
                    "track resolution", "Track unavailable from the selected music source", 503
                ) from exc
        async with s.lock:
            if (
                self.closed
                or epoch != s.serial
                or targets(self.mass).get(pid, ("", None))[1] is not q
            ):
                return "superseded"
            try:
                return await self.commit(s, q, pid, action, seconds, track=track)
            except Exception as exc:
                if action != "scan":
                    raise
                raise ScanError(
                    "queue playback",
                    "Music Assistant could not start playback on this speaker",
                    503,
                ) from exc

    async def commit(  # noqa: PLR0913
        self,
        s: Session,
        q: PlayerQueue,
        pid: str,
        action: str,
        seconds: int,
        *,
        track: Track | None,
    ) -> str:
        """Perform the checked queue operation while holding its lock."""
        queues = self.mass.player_queues
        qid = q.queue_id
        if track:
            source = next(iter(track.provider_mappings)).provider_instance
            if source not in sources(self.mass):
                raise PermissionError
            previous = queues.get_item(qid, 0)
            await queues.play_media(
                queue_id=qid,
                media=track,
                option=QueueOption.REPLACE,
                radio_mode=False,
                shuffle=False,
            )
            first = queues.get_item(qid, 0)
            if not first or first is previous or first.uri != track.uri:
                raise ValueError
            s.cancel()
            s.item = first.queue_item_id
            s.source = source
            queues.set_autoplay(qid, autoplay_enabled=False)
            await queues.set_repeat(qid, RepeatMode.OFF)
        elif not self.current(s, q) or s.source not in sources(self.mass):
            raise PermissionError
        elif action == "pause":
            await queues.pause(qid)
            return "paused"
        elif action == "stop":
            s.cancel()
            await queues.stop(qid)
            s.item = ""
            return "stopped"
        elif action == "resume":
            await queues.play(qid)
            return "starting"
        elif action == "restart":
            await queues.play_index(qid, s.item)
            s.cancel()
        else:
            raise ValueError
        s.starting_until = monotonic() + 30
        s.playback_id = queues.queue_data(qid).session_id
        user = get_current_user()
        if seconds and user:
            s.timer = self.mass.create_task(self.deadline(s, pid, q, seconds, user.user_id))
        return "starting"

    async def deadline(self, s: Session, pid: str, q: PlayerQueue, seconds: int, uid: str) -> None:
        """Count confirmed playing time only and fail closed on session changes."""
        elapsed = 0.0
        waiting = 0
        try:
            while elapsed < seconds:
                await asyncio.sleep(0.25)
                if not self.current(s, q):
                    return
                if q.active and q.state == "playing":
                    elapsed += 0.25
                elif q.state != "paused":
                    waiting += 1
                    if waiting > 120:
                        return
            async with s.lock:
                user = authorize(await self.mass.webserver.auth.get_user(uid))
                with user_auth_context(user):
                    if (
                        not self.closed
                        and s.source in sources(self.mass)
                        and targets(self.mass)[pid][1] is q
                        and q.active
                        and self.current(s, q)
                        and q.state == "playing"
                    ):
                        await self.mass.player_queues.stop(q.queue_id)
        except Exception:  # noqa: BLE001
            self.mass.logger.warning("Card playback deadline unavailable")
