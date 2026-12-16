"""Tests unitaires de la persistance de session et panier cote serveur (storefront)."""

from services.storefront.app.auth_session import CustomerSession
from services.storefront.app.cart import CartItem
from services.storefront.app.session_store import StorefrontSessionStore


def test_storefront_session_store_persists_session_and_cart_across_refresh() -> None:
    store = StorefrontSessionStore()
    item = CartItem(product_id=10, name="KIVIK", unit_price_cents=59_900, warehouse_id=1, max_available=5, quantity=2)
    session = CustomerSession(
        email="client@livingdesign.example",
        access_token="jwt-access",
        refresh_token="jwt-refresh",
        sub="5",
        roles=("customer",),
        customer_id=1,
        expires_at=5000.0,
    )

    # 1. Enregistre un panier anonyme avant connexion
    sid = store.save(None, session=None, cart={10: item}, ttl_seconds=600, now=1000.0)
    assert len(sid) >= 24

    # 2. Connexion client : meme sid conserve, session + panier persistes
    same_sid = store.save(sid, session=session, cart={10: item}, ttl_seconds=600, now=1010.0)
    assert same_sid == sid

    restored = store.get(sid, now=1200.0)
    assert restored is not None
    assert restored.session == session
    assert restored.cart == {10: item}

    # 3. Expiration automatique apres TTL
    assert store.get(sid, now=1700.0) is None

    # 4. Suppression explicite lors de la deconnexion
    sid2 = store.save(None, session=session, cart={}, ttl_seconds=600, now=2000.0)
    store.delete(sid2)
    assert store.get(sid2, now=2005.0) is None
