"""Scope checks shared by HTTP and delayed actions."""

from music_assistant_models.auth import Scope, User, UserRole

from music_assistant.controllers.webserver.helpers.auth_middleware import has_scope


def authorize(user: User | None) -> User:
    """Require a signed-in non-guest with library and player controls."""
    if (
        not user
        or not user.enabled
        or user.role == UserRole.GUEST
        or not all(
            has_scope(user, scope)
            for scope in (
                Scope.PLAYERS_READ,
                Scope.PLAYERS_CONTROL,
                Scope.LIBRARY_READ,
                Scope.QUEUES_READ,
                Scope.QUEUES_CONTROL,
            )
        )
    ):
        raise PermissionError
    return user
