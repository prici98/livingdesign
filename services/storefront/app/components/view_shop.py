"""Vue Boutique : vitrine publique des produits actifs avec stock temps reel et ajout au panier."""

import math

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
CATEGORIES = list(CATEGORY_LABELS.keys())


def _availability_badge(avail: ProductAvailability | None) -> str:
    """Retourne un badge de disponibilite simple et rassurant pour le client."""
    if avail is None or avail.total_available <= 0 or avail.best_warehouse_id is None:
        return badge_html("Epuise", "danger")
    if avail.total_available <= 5:
        return badge_html(f"Dernieres pieces ({avail.total_available})", "warn")
    return badge_html("En stock", "ok")


def render_shop_view(client: StorefrontGatewayClient) -> None:
    """Affiche le catalogue client filtrable et les boutons d'ajout au panier."""
    notice = st.session_state.pop("sf_last_notice", None)
    if notice:
        level, text = notice
        if level == "success":
            st.success(text)
        else:
            st.warning(text)

    f1, f2, f3 = st.columns([3, 2.2, 1.8])
    with f1:
        search_text = st.text_input("Rechercher un meuble ou un objet", placeholder="ex. canape, lampe, chaise...")
    with f2:
        selected_cat = st.selectbox("Collection", CATEGORIES, index=0, format_func=format_category)
    with f3:
        max_price_eur = st.number_input("Budget max (EUR, 0 = tous)", min_value=0, value=0, step=50)

    filter_sig = (search_text.strip(), selected_cat, int(max_price_eur))
    if st.session_state.get("sf_filter_sig") != filter_sig:
        st.session_state["sf_filter_sig"] = filter_sig
        st.session_state["sf_page"] = 0

    current_page = int(st.session_state.get("sf_page", 0))
    offset = current_page * PAGE_SIZE

    with st.spinner("Chargement de la collection..."):
        res = client.list_active_products(
            category=selected_cat,
            search=search_text,
            max_price_cents=int(max_price_eur * 100) if max_price_eur > 0 else None,
            limit=PAGE_SIZE,
            offset=offset,
        )

    if not res.ok:
        st.error(res.error_message or "Impossible de charger la boutique pour le moment.")
        return

    page = ((res.data or {}).get("data") or {}).get("products") or {}
    items = page.get("items") or []
    total = int(page.get("totalCount", 0) or 0)
    has_next = bool(page.get("hasNextPage", False))
    total_pages = max(1, math.ceil(total / PAGE_SIZE))

    st.caption(f"{total} article(s) dans cette selection — page {current_page + 1} sur {total_pages}")

    if not items:
        st.info("Aucun article ne correspond a votre recherche. Essayez un autre mot-cle ou une autre collection.")
        return

    pids = [int(it["productId"]) for it in items if it.get("productId") is not None]
    availability_map = client.get_availability_batch(pids)

    cols = st.columns(3, gap="medium")
    for idx, item in enumerate(items):
        pid = int(item.get("productId", 0) or 0)
        name = str(item.get("name", "Article"))
        price_cents = int(item.get("priceCents", 0) or 0)
        prev_cents = item.get("previousPriceCents")
        discount = compute_discount_pct(price_cents, int(prev_cents) if prev_cents is not None else None)
        avail = availability_map.get(pid)
        in_stock = avail is not None and avail.best_warehouse_id is not None and avail.best_warehouse_available > 0

        price_parts = [f'<span class="sf-price">{format_eur(price_cents)}</span>']
        if prev_cents:
            price_parts.append(f'<span class="sf-old-price">{format_eur(int(prev_cents))}</span>')
        if discount:
            price_parts.append(badge_html(f"-{discount} %", "promo"))

        desc = safe_text(truncate_text(item.get("description"), 105))
        with cols[idx % 3]:
            st.markdown(
                f"""
                <div class="sf-card">
                  <div>
                    <div class="sf-cat">{safe_text(format_category(item.get('category')))}</div>
                    <div class="sf-title">{safe_text(name)}</div>
                    <div class="sf-subtitle">{safe_text(item.get('productType'))}</div>
                    <div class="sf-desc">{desc}</div>
                  </div>
                  <div>
                    <div style="margin-bottom:0.35rem;">{_availability_badge(avail)}</div>
                    <div class="sf-price-row">{"".join(price_parts)}</div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            btn_label = "Ajouter au panier" if in_stock else "Indisponible"
            if st.button(
                btn_label,
                key=f"add_cart_{pid}_{current_page}",
                disabled=not in_stock,
                use_container_width=True,
                type="primary" if in_stock else "secondary",
            ):
                assert avail is not None and avail.best_warehouse_id is not None
                cart = st.session_state.setdefault("sf_cart", {})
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
