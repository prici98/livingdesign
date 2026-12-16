"""Onglet 3 : Catalogue produits GraphQL (recherche, filtres, pagination, attributs, mutations)."""

import math
import time
from uuid import uuid4

import streamlit as st

from ..api_client import GatewayClient
from ..formatters import (
    PRODUCT_STATUS_LABELS,
    compute_discount_pct,
    format_category_label,
    format_eur,
    safe_text,
    truncate_text,
)
from ..lookups import (
    build_product_options,
    fetch_product_options,
    fetch_stock_totals_by_ids,
    fetch_warehouse_options,
    invalidate_lookup_cache,
    pick_free_product_id,
)
from ..theme import status_pill
from .ui_kit import (
    render_chips_html,
    render_empty_state,
    render_error_banner,
    render_rbac_hint,
    render_section_header,
)

CATEGORIES = [
    "ALL",
    "LUMINAIRES",
    "CANAPES_FAUTEUILS",
    "LITS_LITERIE",
    "DECORATION",
    "TEXTILES",
    "RANGEMENT",
    "CUISINE_ARTS_TABLE",
    "TABLES_CHAISES",
    "AUTRES",
]

PRODUCT_STATUSES = ["ALL", "ACTIVE", "INACTIVE"]
PAGE_SIZE = 12

PRODUCTS_QUERY = """
query ListProducts($filter: ProductFilterInput, $limit: Int!, $offset: Int!) {
  products(filter: $filter, limit: $limit, offset: $offset) {
    totalCount
    hasNextPage
    items {
      productId
      name
      productType
      description
      category
      priceCents
      previousPriceCents
      status
      attributes {
        name
        value
      }
    }
  }
}
"""

UPDATE_PRICE_MUTATION = """
mutation UpdatePrice($productId: Int!, $priceCents: Int!) {
  updateProductPrice(productId: $productId, priceCents: $priceCents) {
    productId
    name
    priceCents
    previousPriceCents
  }
}
"""

SET_STATUS_MUTATION = """
mutation SetProductStatus($productId: Int!, $status: ProductStatus!) {
  setProductStatus(productId: $productId, status: $status) {
    productId
    name
    status
  }
}
"""

CREATE_PRODUCT_MUTATION = """
mutation CreateProduct($input: CreateProductInput!) {
  createProduct(input: $input) {
    productId
    name
    category
    priceCents
    status
  }
}
"""


def _stock_badge(available: int | None) -> str:
    """Construit un badge de stock PostgreSQL colore selon la disponibilite."""
    if available is None:
        return status_pill("INFO", display_text="Stock non renseigne")
    if available <= 0:
        return status_pill("CRITICAL", display_text="Rupture de stock")
    if available <= 5:
        unit = "unite" if available == 1 else "unites"
        return status_pill("WARNING", display_text=f"Stock faible : {available} {unit}")
    return status_pill("OK", display_text=f"En stock : {available} unites")


def _render_product_card(item: dict, *, stock_available: int | None = None) -> None:
    """Affiche une fiche produit XSS-safe avec prix, stock PostgreSQL, remise et attributs."""
    price_cents = int(item.get("priceCents", 0) or 0)
    prev_cents = item.get("previousPriceCents")
    discount_pct = compute_discount_pct(price_cents, int(prev_cents) if prev_cents is not None else None)

    price_parts = [f'<span class="ld-price-main">{format_eur(price_cents)}</span>']
    if prev_cents:
        price_parts.append(f'<span class="ld-price-old">{format_eur(int(prev_cents))}</span>')
    if discount_pct:
        price_parts.append(status_pill("OK", display_text=f"-{discount_pct} %"))
    price_parts.append(_stock_badge(stock_available))
    price_html = "".join(price_parts)

    attrs = item.get("attributes") or []
    attr_chips = [f"{a.get('name')}: {a.get('value')}" for a in attrs[:6] if isinstance(a, dict)]
    chips_html = render_chips_html(attr_chips) or '<div class="ld-muted">Aucun attribut specifique</div>'

    raw_status = str(item.get("status", "ACTIVE"))
    status_label = PRODUCT_STATUS_LABELS.get(raw_status.upper(), raw_status)
    category_label = safe_text(format_category_label(item.get("category")))
    product_type = safe_text(item.get("productType"))
    description = safe_text(truncate_text(item.get("description"), 125), fallback="")
    desc_html = f'<div class="ld-muted" style="margin-top:0.35rem;">{description}</div>' if description else ""

    st.markdown(
        f"""
        <div class="ld-card">
          <div class="ld-card-row">
            <div class="ld-card-title">{safe_text(item.get('name'))}</div>
            <div>{status_pill(raw_status, display_text=status_label)}</div>
          </div>
          <div class="ld-muted">{category_label} — {product_type}</div>
          {desc_html}
          <div class="ld-price-row">{price_html}</div>
          {chips_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_catalog_tab(client: GatewayClient) -> None:
    """Affiche la galerie produits alimentee par l'API GraphQL et les mutations par nom de produit."""
    render_section_header(
        "Catalogue produits",
        "Exploration multicritere GraphQL, attributs dynamiques et administration des tarifs.",
    )

    f1, f2, f3, f4 = st.columns([3, 2, 1.5, 1.7])
    with f1:
        search_text = st.text_input("Rechercher un produit", placeholder="ex. canape, lampe, table...")
    with f2:
        selected_category = st.selectbox("Categorie", CATEGORIES, index=0, format_func=format_category_label)
    with f3:
        selected_status = st.selectbox(
            "Statut",
            PRODUCT_STATUSES,
            index=0,
            format_func=lambda s: PRODUCT_STATUS_LABELS.get(s, s),
        )
    with f4:
        max_price_eur = st.number_input("Prix max (EUR, 0 = illimite)", min_value=0, value=0, step=50)

    filter_signature = (search_text.strip(), selected_category, selected_status, int(max_price_eur))
    if st.session_state.get("catalog_filter_sig") != filter_signature:
        st.session_state["catalog_filter_sig"] = filter_signature
        st.session_state["catalog_page"] = 0

    current_page = int(st.session_state.get("catalog_page", 0))
    offset = current_page * PAGE_SIZE

    gql_filter: dict = {}
    if selected_category != "ALL":
        gql_filter["category"] = selected_category
    if selected_status != "ALL":
        gql_filter["status"] = selected_status
    if max_price_eur > 0:
        gql_filter["maxPriceCents"] = int(max_price_eur * 100)
    if search_text.strip():
        gql_filter["search"] = search_text.strip()

    with st.spinner("Interrogation du catalogue GraphQL..."):
        res = client.query_catalog(
            PRODUCTS_QUERY,
            variables={"filter": gql_filter or None, "limit": PAGE_SIZE, "offset": offset},
        )

    visible_items: list[dict] = []
    if not res.ok:
        render_error_banner(res, context="le catalogue produits")
    else:
        page = (res.data or {}).get("data", {}).get("products", {})
        visible_items = page.get("items", [])
        total = int(page.get("totalCount", 0) or 0)
        has_next = bool(page.get("hasNextPage", False))
        total_pages = max(1, math.ceil(total / PAGE_SIZE))

        st.caption(
            f"{total} produit(s) trouve(s) — page {current_page + 1} / {total_pages} "
            f"— latence GraphQL : {res.latency_ms} ms"
        )

        if not visible_items:
            render_empty_state(
                "Aucun produit ne correspond a votre recherche",
                "Essayez de retirer un filtre de categorie, de statut ou d'augmenter le prix maximum.",
            )
        else:
            page_pids = [int(it["productId"]) for it in visible_items if it.get("productId") is not None]
            stock_cache: dict[int, tuple[float, int | None]] = st.session_state.setdefault("catalog_stock_cache", {})
            now_mono = time.monotonic()
            missing_stock = [p for p in page_pids if p not in stock_cache or stock_cache[p][0] <= now_mono]
            if missing_stock:
                for p, qty in fetch_stock_totals_by_ids(client, missing_stock).items():
                    stock_cache[p] = (now_mono + 25.0, qty)
            stock_by_pid = {p: stock_cache[p][1] for p in page_pids if p in stock_cache}
            cols = st.columns(2, gap="medium")
            for idx, item in enumerate(visible_items):
                pid = int(item.get("productId", 0) or 0)
                with cols[idx % 2]:
                    _render_product_card(item, stock_available=stock_by_pid.get(pid))

            if total_pages > 1:
                p_prev, p_info, p_next = st.columns([1.2, 3, 1.2])
                with p_prev:
                    if st.button("Page precedente", disabled=current_page <= 0, use_container_width=True):
                        st.session_state["catalog_page"] = max(0, current_page - 1)
                        st.rerun()
                with p_info:
                    st.markdown(
                        f"<div style='text-align:center;padding-top:0.45rem;' class='ld-muted'>"
                        f"Page <strong>{current_page + 1}</strong> sur <strong>{total_pages}</strong>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with p_next:
                    if st.button("Page suivante", disabled=not has_next, use_container_width=True):
                        st.session_state["catalog_page"] = current_page + 1
                        st.rerun()

    st.divider()
    with st.expander("Administration catalogue (Mutations GraphQL — roles admin / catalog_manager)"):
        render_rbac_hint({"admin", "catalog_manager"}, action_label="les modifications du catalogue")
        lookup_cache: dict = st.session_state.setdefault("lookup_cache", {})
        product_options = (
            build_product_options(visible_items)
            if visible_items
            else fetch_product_options(client, cache=lookup_cache)
        )

        admin_action = st.radio(
            "Action d'administration",
            ["Modifier un prix", "Activer / Desactiver", "Nouveau produit"],
            horizontal=True,
            key="catalog_admin_action",
        )

        if admin_action == "Modifier un prix":
            if not product_options:
                st.info("Connectez-vous ou affichez des produits pour modifier un tarif.")
            else:
                selected_for_price = st.selectbox(
                    "Produit a tarifer",
                    product_options,
                    format_func=lambda opt: opt.label,
                    key="admin_price_product",
                )
                default_eur = max(0.01, round(selected_for_price.price_cents / 100.0, 2))
                with st.form("update_price_form"):
                    new_price_eur = st.number_input(
                        "Nouveau prix (EUR)",
                        min_value=0.01,
                        value=default_eur,
                        step=5.00,
                        format="%.2f",
                    )
                    submitted_price = st.form_submit_button(
                        "Appliquer le nouveau prix",
                        use_container_width=True,
                        type="primary",
                    )

                if submitted_price:
                    new_price_cents = int(round(float(new_price_eur) * 100))
                    with st.spinner("Mise a jour du tarif..."):
                        mut_res = client.query_catalog(
                            UPDATE_PRICE_MUTATION,
                            variables={"productId": selected_for_price.product_id, "priceCents": new_price_cents},
                        )
                    if mut_res.ok:
                        invalidate_lookup_cache(lookup_cache)
                        updated = (mut_res.data or {}).get("data", {}).get("updateProductPrice", {})
                        st.success(
                            f"Prix mis a jour pour {updated.get('name')} : "
                            f"{format_eur(int(updated.get('priceCents', 0) or 0))}"
                        )
                    else:
                        render_error_banner(mut_res, context="la modification du prix")

        elif admin_action == "Activer / Desactiver":
            if not product_options:
                st.info("Connectez-vous ou affichez des produits pour modifier un statut.")
            else:
                selected_for_status = st.selectbox(
                    "Produit a modifier",
                    product_options,
                    format_func=lambda opt: opt.label,
                    key="admin_status_product",
                )
                default_status_idx = 1 if selected_for_status.status == "ACTIVE" else 0
                with st.form("set_status_form"):
                    target_status = st.selectbox(
                        "Nouveau statut",
                        ["ACTIVE", "INACTIVE"],
                        index=default_status_idx,
                        format_func=lambda s: PRODUCT_STATUS_LABELS.get(s, s),
                    )
                    submitted_status = st.form_submit_button(
                        "Mettre a jour le statut",
                        use_container_width=True,
                        type="primary",
                    )

                if submitted_status:
                    with st.spinner("Mise a jour du statut..."):
                        status_res = client.query_catalog(
                            SET_STATUS_MUTATION,
                            variables={"productId": selected_for_status.product_id, "status": target_status},
                        )
                    if status_res.ok:
                        invalidate_lookup_cache(lookup_cache)
                        updated = (status_res.data or {}).get("data", {}).get("setProductStatus", {})
                        st.success(
                            f"Statut mis a jour pour {updated.get('name')} : "
                            f"{PRODUCT_STATUS_LABELS.get(str(updated.get('status', '')), updated.get('status'))}"
                        )
                    else:
                        render_error_banner(status_res, context="la modification du statut produit")

        else:
            # Entrepots lisibles seulement par admin / logistics / analyst : un catalog_manager
            # cree le produit, puis la logistique initialise son stock (onglet Logistique).
            warehouse_options = fetch_warehouse_options(client, cache=lookup_cache)
            with st.form("create_product_form", clear_on_submit=True):
                c1, c2 = st.columns(2)
                new_name = c1.text_input("Nom du produit", placeholder="ex. FJALLBO")
                new_type = c2.text_input("Type de produit", placeholder="ex. Etagere murale")
                c3, c4 = st.columns(2)
                new_category = c3.selectbox(
                    "Categorie",
                    [c for c in CATEGORIES if c != "ALL"],
                    format_func=format_category_label,
                )
                new_price = c4.number_input("Prix (EUR)", min_value=0.01, value=89.90, step=5.00, format="%.2f")
                new_desc = st.text_area("Description", placeholder="Description concise du produit...", height=80)
                if warehouse_options:
                    st.markdown("**Stock initial** (sans stock, le produit apparait en rupture)")
                    s1, s2, s3 = st.columns([2.4, 1.3, 1.3])
                    init_warehouse = s1.selectbox(
                        "Entrepot de stockage",
                        warehouse_options,
                        format_func=lambda opt: opt.label,
                    )
                    init_quantity = s2.number_input("Quantite initiale", min_value=0, value=20, step=1)
                    init_threshold = s3.number_input("Seuil d'alerte", min_value=0, value=5, step=1)
                else:
                    init_warehouse, init_quantity, init_threshold = None, 0, 5
                    st.caption(
                        "Stock initial non disponible pour votre profil : un compte admin ou logistics "
                        "devra l'initialiser dans l'onglet Logistique."
                    )
                submitted_create = st.form_submit_button(
                    "Creer le produit",
                    use_container_width=True,
                    type="primary",
                )

            if submitted_create:
                if not new_name.strip() or not new_type.strip() or not new_desc.strip():
                    st.warning("Veuillez renseigner le nom, le type et la description du produit.")
                else:
                    # Identifiants techniques generes automatiquement (invisibles pour l'utilisateur).
                    # Verifie qu'aucune ancienne ligne de stock n'existe deja pour cet identifiant.
                    auto_product_id = pick_free_product_id(client, int(time.time()) % 800_000 + 100_000)
                    auto_source_uid = f"ld-{uuid4().hex[:10]}"
                    payload = {
                        "productId": auto_product_id,
                        "sourceUid": auto_source_uid,
                        "name": new_name.strip(),
                        "productType": new_type.strip(),
                        "description": new_desc.strip(),
                        "category": new_category,
                        "priceCents": int(round(float(new_price) * 100)),
                        "status": "ACTIVE",
                    }
                    with st.spinner("Creation du produit dans le catalogue..."):
                        create_res = client.query_catalog(CREATE_PRODUCT_MUTATION, variables={"input": payload})
                    if create_res.ok:
                        invalidate_lookup_cache(lookup_cache)
                        created = (create_res.data or {}).get("data", {}).get("createProduct", {})
                        created_price = format_eur(int(created.get("priceCents", 0) or 0))
                        st.success(f"Produit '{created.get('name')}' cree ({created_price}).")
                        new_pid = int(created.get("productId") or auto_product_id)
                        if init_warehouse is not None:
                            # Initialise la ligne inventory.stock : sinon le produit est vu en rupture.
                            with st.spinner("Initialisation du stock..."):
                                stock_res = client.create_stock(
                                    product_id=new_pid,
                                    warehouse_id=init_warehouse.warehouse_id,
                                    quantity=int(init_quantity),
                                    low_stock_threshold=int(init_threshold),
                                )
                            if stock_res.ok:
                                st.success(
                                    f"Stock initialise : {int(init_quantity)} unite(s) "
                                    f"a {init_warehouse.name}."
                                )
                            else:
                                render_error_banner(stock_res, context="l'initialisation du stock")
                                st.info("Le produit existe : ajustez son stock dans l'onglet Logistique.")
                        else:
                            st.warning(
                                "Produit cree sans stock : il restera en rupture tant qu'un compte "
                                "admin ou logistics n'aura pas renseigne son stock (onglet Logistique)."
                            )
                        # Force la relecture du stock au prochain affichage (cache de 25 s).
                        st.session_state.pop("catalog_stock_cache", None)
                    else:
                        render_error_banner(create_res, context="la creation d'un produit")
