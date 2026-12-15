"""Vue Boutique : vitrine publique des produits actifs avec cache court, stock reel et panier."""

import math
import time

import streamlit as st

from ..cart import CartItem, add_item
from ..client import ProductAvailability, StorefrontGatewayClient
from ..formatters import (
    CATEGORY_LABELS,
    compute_discount_pct,
    format_category,
    format_eur,
    safe_text,
    truncate_text,
)
from ..theme import badge_html

PAGE_SIZE = 9
CACHE_TTL_SECONDS = 25.0
CATEGORIES = list(CATEGORY_LABELS.keys())


def _availability_badge(avail: ProductAvailability | None) -> str:
    """Retourne un badge de disponibilite simple et rassurant pour le client."""
    if avail is None or avail.total_available <= 0 or avail.best_warehouse_id is None:
        return badge_html("Epuise", "danger")
    if avail.total_available <= 5:
        return badge_html(f"Dernieres pieces ({avail.total_available})", "warn")
    return badge_html("En stock", "ok")


def _get_cached_page(
    client: StorefrontGatewayClient,
    *,
    filter_sig: tuple[str, str, int],
    page_idx: int,
) -> tuple[bool, str | None, list[dict], int, bool]:
    """Recupere une page produits avec cache court de 25 s pour eviter les appels redondants."""
    cache: dict = st.session_state.setdefault("sf_page_cache", {})
    key = (filter_sig, page_idx)
    now = time.monotonic()
    cached = cache.get(key)
    if cached and cached[0] > now:
        return cached[1]

    search_text, selected_cat, max_price_eur = filter_sig
    res = client.list_active_products(
        category=selected_cat,
        search=search_text,
        max_price_cents=int(max_price_eur * 100) if max_price_eur > 0 else None,
        limit=PAGE_SIZE,
        offset=page_idx * PAGE_SIZE,
    )
    if not res.ok:
        return False, res.error_message, [], 0, False

    page = ((res.data or {}).get("data") or {}).get("products") or {}
    result = (
        True,
        None,
        list(page.get("items") or []),
        int(page.get("totalCount", 0) or 0),
        bool(page.get("hasNextPage", False)),
    )
    cache[key] = (now + CACHE_TTL_SECONDS, result)
    return result


def _get_cached_availability(
    client: StorefrontGatewayClient,
    product_ids: list[int],
) -> dict[int, ProductAvailability]:
    """Met en cache la disponibilite produit 25 s afin de rendre l'ajout au panier instantane."""
    cache: dict[int, tuple[float, ProductAvailability]] = st.session_state.setdefault("sf_stock_cache", {})
    now = time.monotonic()
    missing = [pid for pid in product_ids if pid not in cache or cache[pid][0] <= now]
    if missing:
        fetched = client.get_availability_batch(missing)
        for pid, avail in fetched.items():
            cache[pid] = (now + CACHE_TTL_SECONDS, avail)
    return {pid: cache[pid][1] for pid in product_ids if pid in cache}


def render_shop_view(client: StorefrontGatewayClient) -> None:
    """Affiche le catalogue client filtrable et les boutons d'ajout au panier."""
    notice = st.session_state.pop("sf_last_notice", None)
    if notice:
        level, text = notice
        if level == "success":
            st.success(text)
        else:
            st.warning(text)

    f1, f2, f3, f4 = st.columns([2.8, 2.0, 1.5, 1.3])
    with f1:
        search_text = st.text_input("Rechercher un meuble ou un objet", placeholder="ex. canape, lampe, chaise...")
    with f2:
        selected_cat = st.selectbox("Collection", CATEGORIES, index=0, format_func=format_category)
    with f3:
        max_price_eur = st.number_input("Budget max (EUR, 0 = tous)", min_value=0, value=0, step=50)
    with f4:
        st.markdown("<div style='height:1.85rem;'></div>", unsafe_allow_html=True)
        only_in_stock = st.toggle("En stock seul.", value=False, key="sf_only_in_stock")

    filter_sig = (search_text.strip(), selected_cat, int(max_price_eur))
    if st.session_state.get("sf_filter_sig") != filter_sig:
        st.session_state["sf_filter_sig"] = filter_sig
        st.session_state["sf_page"] = 0

    current_page = int(st.session_state.get("sf_page", 0))

    with st.spinner("Chargement de la collection..."):
        ok, error_msg, items, total, has_next = _get_cached_page(
            client,
            filter_sig=filter_sig,
            page_idx=current_page,
        )

    if not ok:
        st.error(error_msg or "Impossible de charger la boutique pour le moment.")
        return

    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    pids = [int(it["productId"]) for it in items if it.get("productId") is not None]
    availability_map = _get_cached_availability(client, pids) if pids else {}

    displayed_items = [
        it
        for it in items
        if not only_in_stock
        or (
            availability_map.get(int(it.get("productId", 0) or 0)) is not None
            and availability_map[int(it["productId"])].best_warehouse_available > 0
        )
    ]

    st.caption(
        f"{total} article(s) dans cette selection — page {current_page + 1} sur {total_pages}"
    )

    if not displayed_items:
        st.info("Aucun article disponible ne correspond a votre recherche. Essayez un autre mot-cle ou filtre.")
        return

    cart: dict[int, CartItem] = st.session_state.setdefault("sf_cart", {})
    cols = st.columns(3, gap="medium")
    for idx, item in enumerate(displayed_items):
        pid = int(item.get("productId", 0) or 0)
        name = str(item.get("name", "Article"))
        price_cents = int(item.get("priceCents", 0) or 0)
        prev_cents = item.get("previousPriceCents")
        discount = compute_discount_pct(price_cents, int(prev_cents) if prev_cents is not None else None)
        avail = availability_map.get(pid)
        in_stock = avail is not None and avail.best_warehouse_id is not None and avail.best_warehouse_available > 0
        in_cart_qty = cart[pid].quantity if pid in cart else 0

        price_parts = [f'<span class="sf-price">{format_eur(price_cents)}</span>']
        if prev_cents:
            price_parts.append(f'<span class="sf-old-price">{format_eur(int(prev_cents))}</span>')
        if discount:
            price_parts.append(badge_html(f"-{discount} %", "promo"))

        badges_row = _availability_badge(avail)
        if in_cart_qty > 0:
            badges_row += " " + badge_html(f"Dans le panier ({in_cart_qty})", "promo")

        attrs = item.get("attributes") or []
        dims = " · ".join(f"{a.get('name')}: {a.get('value')}" for a in attrs[:3] if isinstance(a, dict))
        dims_html = (
            f'<div class="sf-subtitle" style="font-size:0.76rem;margin-top:0.2rem;">{safe_text(dims)}</div>'
            if dims
            else ""
        )

        desc = safe_text(truncate_text(item.get("description"), 98))
        with cols[idx % 3]:
            st.markdown(
                f"""
                <div class="sf-card">
                  <div>
                    <div class="sf-cat">{safe_text(format_category(item.get('category')))}</div>
                    <div class="sf-title">{safe_text(name)}</div>
                    <div class="sf-subtitle">{safe_text(item.get('productType'))}</div>
                    <div class="sf-desc">{desc}</div>
                    {dims_html}
                  </div>
                  <div>
                    <div style="margin-bottom:0.35rem;display:flex;gap:0.35rem;flex-wrap:wrap;">{badges_row}</div>
                    <div class="sf-price-row">{"".join(price_parts)}</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if not in_stock:
                btn_label = "Indisponible"
            elif in_cart_qty > 0:
                btn_label = f"Ajouter encore (+1) · {in_cart_qty} au panier"
            else:
                btn_label = "Ajouter au panier"

            at_limit = avail is not None and in_cart_qty >= avail.best_warehouse_available
            if st.button(
                btn_label,
                key=f"add_cart_{pid}_{current_page}",
                disabled=(not in_stock) or at_limit,
                use_container_width=True,
                type="primary" if in_stock else "secondary",
            ):
                assert avail is not None and avail.best_warehouse_id is not None
                st.session_state["sf_cart"] = add_item(
                    cart,
                    CartItem(
                        product_id=pid,
                        name=name,
                        unit_price_cents=price_cents,
                        warehouse_id=avail.best_warehouse_id,
                        max_available=avail.best_warehouse_available,
                        quantity=1,
                    ),
                )
                st.toast(f"'{name}' ajoute a votre panier.")
                st.rerun()

    if total_pages > 1:
        st.write("")
        p_prev, p_info, p_next = st.columns([1.2, 3, 1.2])
        with p_prev:
            if st.button("Page precedente", disabled=current_page <= 0, use_container_width=True):
                st.session_state["sf_page"] = max(0, current_page - 1)
                st.rerun()
        with p_info:
            st.markdown(
                f"<div style='text-align:center;padding-top:0.45rem;color:var(--sf-muted);'>"
                f"Page <strong>{current_page + 1}</strong> sur <strong>{total_pages}</strong>"
                f"</div>",
                unsafe_allow_html=True,
            )
        with p_next:
            if st.button("Page suivante", disabled=not has_next, use_container_width=True):
                st.session_state["sf_page"] = current_page + 1
                st.rerun()
