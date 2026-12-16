"""Gestion legere de session JWT client pour la boutique LivingDesign."""

import base64
import json
import time
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CustomerSession:
    """Identite cliente authentifiee par JWT aupres du service Auth."""

    email: str
    access_token: str
    refresh_token: str
    sub: str
    roles: tuple[str, ...]
    customer_id: int | None
    expires_at: float

    @property
    def is_expired(self) -> bool:
        return time.time() >= self.expires_at


def decode_jwt_claims_unverified(token: str) -> dict[str, Any]:
    """Lit la charge utile JSON d'un JWT (non sensible) pour l'affichage UI uniquement."""
    parts = token.split(".")
    if len(parts) != 3:
        return {}
    payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
    # Ignore les jetons malformes cote UI : la verification cryptographique reste faite par Auth/Gateway.
    try:
        raw = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def build_customer_session(
    *,
    email: str,
    access_token: str,
    refresh_token: str,
    expires_in: int = 900,
) -> CustomerSession:
    """Construit une session cliente a partir de la reponse de POST /api/v1/auth/login."""
    claims = decode_jwt_claims_unverified(access_token)
    sub = str(claims.get("sub", ""))
    raw_roles = claims.get("roles")
    roles = tuple(str(r) for r in raw_roles) if isinstance(raw_roles, list) else ()
    raw_cid = claims.get("customer_id")
    customer_id = int(raw_cid) if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) else None
    raw_exp = claims.get("exp")
    expires_at = float(raw_exp) if isinstance(raw_exp, (int, float)) else (time.time() + max(60, int(expires_in)))
    return CustomerSession(
        email=email,
        access_token=access_token,
        refresh_token=refresh_token,
        sub=sub,
        roles=roles,
        customer_id=customer_id,
        expires_at=expires_at,
    )
