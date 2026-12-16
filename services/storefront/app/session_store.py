"""Stockage de session et panier cote serveur (BFF) pour survivre a F5 sans exposer le JWT."""

import secrets
import threading
import time
from dataclasses import dataclass

from .auth_session import CustomerSession
from .cart import CartItem

STOREFRONT_COOKIE_NAME = "ld_sf_sid"
DEFAULT_STOREFRONT_TTL_SECONDS = 3600


@dataclass(frozen=True)
class StoredShopperState:
    """Etat client (session JWT et panier) conserve cote serveur derriere un cookie opaque."""

    session: CustomerSession | None
    cart: dict[int, CartItem]
    expires_at: float


class StorefrontSessionStore:
    """Registre thread-safe de sessions boutique opaques avec expiration automatique."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, StoredShopperState] = {}

    def _purge_expired_locked(self, now: float) -> None:
        expired = [sid for sid, state in self._states.items() if state.expires_at <= now]
        for sid in expired:
            self._states.pop(sid, None)

    def get(self, sid: str | None, *, now: float | None = None) -> StoredShopperState | None:
        """Retourne l'etat actif associe a sid, ou None si absent ou expire."""
        if not sid:
            return None
        current = time.time() if now is None else now
        with self._lock:
            self._purge_expired_locked(current)
            state = self._states.get(sid)
            if state is None:
                return None
            return StoredShopperState(
                session=state.session,
                cart=dict(state.cart),
                expires_at=state.expires_at,
            )

    def save(
        self,
        sid: str | None,
        *,
        session: CustomerSession | None,
        cart: dict[int, CartItem],
        ttl_seconds: int = DEFAULT_STOREFRONT_TTL_SECONDS,
        now: float | None = None,
    ) -> str:
        """Cree ou met a jour l'etat client cote serveur et retourne son identifiant opaque."""
        current = time.time() if now is None else now
        with self._lock:
            self._purge_expired_locked(current)
            effective_sid = sid if (sid and sid in self._states) else secrets.token_urlsafe(24)
            self._states[effective_sid] = StoredShopperState(
                session=session,
                cart=dict(cart),
                expires_at=current + ttl_seconds,
            )
            return effective_sid

    def delete(self, sid: str | None) -> None:
        """Supprime immediatement l'etat associe a sid."""
        if not sid:
            return
        with self._lock:
            self._states.pop(sid, None)
