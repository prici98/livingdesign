"""Tests unitaires de la logique panier et des formateurs XSS-safe de la boutique."""

import importlib.util
from pathlib import Path

STOREFRONT_APP = Path(__file__).resolve().parents[1] / "app"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, STOREFRONT_APP / filename)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_cart_mod = _load("storefront_cart", "cart.py")
_fmt_mod = _load("storefront_formatters", "formatters.py")

CartItem = _cart_mod.CartItem
add_item = _cart_mod.add_item
update_quantity = _cart_mod.update_quantity
remove_item = _cart_mod.remove_item
cart_total_cents = _cart_mod.cart_total_cents
cart_item_count = _cart_mod.cart_item_count
exceeds_payment_limit = _cart_mod.exceeds_payment_limit
to_order_items_payload = _cart_mod.to_order_items_payload


def test_cart_add_increment_clamp_and_remove() -> None:
    cart: dict = {}
    sofa = CartItem(product_id=10, name="KIVIK", unit_price_cents=59_900, warehouse_id=2, max_available=2)
    cart = add_item(cart, sofa)
    cart = add_item(cart, sofa)
    # Ne peut pas depasser le stock disponible (2)
    cart = add_item(cart, sofa)
    assert cart_item_count(cart) == 2
    assert cart_total_cents(cart) == 119_800

    cart = update_quantity(cart, 10, -1)
    assert cart_item_count(cart) == 1
    cart = update_quantity(cart, 10, -1)
    assert cart == {}


def test_cart_payment_limit_and_order_payload() -> None:
    cart: dict = {}
    expensive = CartItem(product_id=99, name="VIMLE", unit_price_cents=189_000, warehouse_id=1, max_available=5)
    cart = add_item(cart, expensive)
    assert exceeds_payment_limit(cart) is False

    cart = add_item(cart, expensive)
    assert exceeds_payment_limit(cart) is True
    assert to_order_items_payload(cart) == [{"product_id": 99, "warehouse_id": 1, "quantity": 2}]

    cart = remove_item(cart, 99)
    assert to_order_items_payload(cart) == []


def test_storefront_formatters_escape_xss_and_compute_discount() -> None:
    assert _fmt_mod.safe_text("<script>x</script>") == "&lt;script&gt;x&lt;/script&gt;"
    assert _fmt_mod.format_eur(4990) == "49,90 EUR"
    assert _fmt_mod.compute_discount_pct(7500, 10000) == 25
    assert _fmt_mod.format_category("LUMINAIRES") == "Luminaires"
    assert _fmt_mod.format_order_status("PAID") == "Confirmee et payee"
