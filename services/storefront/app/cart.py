"""Logique metier pure du panier client (sans dependance Streamlit ni HTTP)."""

from dataclasses import dataclass

PAYMENT_LIMIT_CENTS = 300_000


@dataclass(frozen=True)
class CartItem:
    """Ligne d'article dans le panier client avec l'entrepot le mieux approvisionne."""

    product_id: int
    name: str
    unit_price_cents: int
    warehouse_id: int
    max_available: int
    quantity: int = 1

    @property
    def subtotal_cents(self) -> int:
        return self.unit_price_cents * self.quantity


def add_item(cart: dict[int, CartItem], item: CartItem) -> dict[int, CartItem]:
    """Ajoute un produit au panier ou incremente sa quantite dans la limite du stock disponible."""
    updated = dict(cart)
    existing = updated.get(item.product_id)
    if existing is None:
        qty = min(max(item.quantity, 1), max(item.max_available, 1))
        updated[item.product_id] = CartItem(
            product_id=item.product_id,
            name=item.name,
            unit_price_cents=item.unit_price_cents,
            warehouse_id=item.warehouse_id,
            max_available=item.max_available,
            quantity=qty,
        )
    else:
        new_qty = min(existing.quantity + max(item.quantity, 1), max(existing.max_available, 1))
        updated[item.product_id] = CartItem(
            product_id=existing.product_id,
            name=existing.name,
            unit_price_cents=existing.unit_price_cents,
            warehouse_id=existing.warehouse_id,
            max_available=existing.max_available,
            quantity=new_qty,
        )
    return updated


def update_quantity(cart: dict[int, CartItem], product_id: int, delta: int) -> dict[int, CartItem]:
    """Modifie la quantite d'un article (+1 / -1) et le retire si la quantite tombe a 0."""
    updated = dict(cart)
    existing = updated.get(product_id)
    if existing is None:
        return updated
    new_qty = existing.quantity + delta
    if new_qty <= 0:
        updated.pop(product_id, None)
    else:
        clamped = min(new_qty, max(existing.max_available, 1))
        updated[product_id] = CartItem(
            product_id=existing.product_id,
            name=existing.name,
            unit_price_cents=existing.unit_price_cents,
            warehouse_id=existing.warehouse_id,
            max_available=existing.max_available,
            quantity=clamped,
        )
    return updated


def remove_item(cart: dict[int, CartItem], product_id: int) -> dict[int, CartItem]:
    """Retire un article du panier."""
    updated = dict(cart)
    updated.pop(product_id, None)
    return updated


def cart_total_cents(cart: dict[int, CartItem]) -> int:
    """Calcule le montant total du panier en centimes entiers."""
    return sum(item.subtotal_cents for item in cart.values())


def cart_item_count(cart: dict[int, CartItem]) -> int:
    """Retourne le nombre total d'articles dans le panier."""
    return sum(item.quantity for item in cart.values())


def exceeds_payment_limit(cart: dict[int, CartItem]) -> bool:
    """Indique si le total depasse le plafond ADR-001 (3 000,00 EUR)."""
    return cart_total_cents(cart) > PAYMENT_LIMIT_CENTS


def to_order_items_payload(cart: dict[int, CartItem]) -> list[dict[str, int]]:
    """Transforme le panier en liste d'articles conforme a POST /api/v1/orders."""
    return [
        {
            "product_id": item.product_id,
            "warehouse_id": item.warehouse_id,
            "quantity": item.quantity,
        }
        for item in cart.values()
        if item.quantity > 0
    ]
