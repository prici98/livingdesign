"""Stockage de session cote serveur (BFF) pour persister l'authentification apres F5 sans exposer le JWT."""

import secrets
import threading
import time
from dataclasses import dataclass

SESSION_COOKIE_NAME = "ld_sid"
DEFAULT_SESSION_TTL_SECONDS = 900


@dataclass(frozen=True)
class StoredSession:
    """Session utilisateur conservee cote serveur et referencee par un identifiant opaque."""

    access_token: str
    user_email: str
    refresh_token: str | None = None
    expires_at: float = 0.0


class ServerSessionStore:
    """Registre thread-safe de sessions opaques avec expiration automatique."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, StoredSession] = {}

    def _purge_expired_locked(self, now: float) -> None:
        expired_keys = [sid for sid, sess in self._sessions.items() if sess.expires_at <= now]
        for sid in expired_keys:
            self._sessions.pop(sid, None)

    def create(
        self,
        *,
        access_token: str,
        user_email: str,
        refresh_token: str | None = None,
        ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        now: float | None = None,
    ) -> str:
        """Cree une session opaque et retourne son identifiant aleatoire."""
        current = time.time() if now is None else now
        sid = secrets.token_urlsafe(24)
        with self._lock:
            self._purge_expired_locked(current)
            self._sessions[sid] = StoredSession(
                access_token=access_token,
                user_email=user_email,
                refresh_token=refresh_token,
                expires_at=current + ttl_seconds,
            )
        return sid

    def get(self, sid: str | None, *, now: float | None = None) -> StoredSession | None:
        """Retourne la session active associee a sid, ou None si absente ou expiree."""
        if not sid:
            return None
        current = time.time() if now is None else now
        with self._lock:
            self._purge_expired_locked(current)
            return self._sessions.get(sid)

    def update(
        self,
        sid: str,
        *,
        access_token: str,
        refresh_token: str | None = None,
        ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        now: float | None = None,
    ) -> None:
        """Met a jour le jeton d'une session existante (ex. apres refresh)."""
        current = time.time() if now is None else now
        with self._lock:
            existing = self._sessions.get(sid)
            if existing is None:
                return
            self._sessions[sid] = StoredSession(
                access_token=access_token,
                user_email=existing.user_email,
                refresh_token=refresh_token if refresh_token is not None else existing.refresh_token,
                expires_at=current + ttl_seconds,
            )

    def delete(self, sid: str | None) -> None:
        """Revoque immediatement une session lors de la deconnexion."""
        if not sid:
            return
        with self._lock:
            self._sessions.pop(sid, None)
