"""Onglet 3 : Catalogue produits GraphQL (recherche, filtres, attributs dynamiques, mutations)."""

import streamlit as st

from ..api_client import GatewayClient
from ..theme import format_eur, status_pill
from .error_banner import render_api_error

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


def render_catalog_tab(client: GatewayClient) -> None:
    """Affiche la galerie produits alimentee par l'API GraphQL et les mutations d'administration."""
    st.subheader("Catalogue produits (GraphQL)")

    f1, f2, f3 = st.columns([3, 2, 2])
    with f1:
        search_text = st.text_input("Rechercher un produit", placeholder="ex. canape, lampe, table...")
    with f2:
        selected_category = st.selectbox("Categorie", CATEGORIES, index=0)
    with f3:
        max_price_eur = st.number_input("Prix max (EUR, 0 = illimite)", min_value=0, value=0, step=50)

    gql_filter: dict = {}
    if selected_category != "ALL":
        gql_filter["category"] = selected_category
    if max_price_eur > 0:
        gql_filter["maxPriceCents"] = int(max_price_eur * 100)
    if search_text.strip():
        gql_filter["search"] = search_text.strip()

    res = client.query_catalog(
        PRODUCTS_QUERY,
        variables={"filter": gql_filter or None, "limit": 20, "offset": 0},
    )

    if not res.ok:
        render_api_error(res, context="le catalogue produits")
    else:
        page = (res.data or {}).get("data", {}).get("products", {})
        items = page.get("items", [])
        total = page.get("totalCount", 0)
        st.caption(f"{total} produit(s) trouve(s) — latence GraphQL : {res.latency_ms} ms")

        if not items:
            st.info("Aucun produit ne correspond a votre recherche.")
        else:
            cols = st.columns(2)
            for idx, item in enumerate(items):
                with cols[idx % 2]:
                    price_html = f"<strong>{format_eur(int(item['priceCents']))}</strong>"
                    if item.get("previousPriceCents"):
                        old_p = format_eur(int(item["previousPriceCents"]))
                        price_html += f' <span class="ld-muted" style="text-decoration:line-through;">{old_p}</span>'

                    attrs = item.get("attributes") or []
                    attrs_joined = ", ".join(f"{a['name']}: {a['value']}" for a in attrs[:4])
                    attrs_text = attrs_joined or "Aucun attribut specifique"
                    st.markdown(
                        f"""
                        <div class="ld-card">
                          <div style="display:flex;justify-content:space-between;align-items:center;">
                            <div class="ld-card-title">{item.get('name')} (#{item.get('productId')})</div>
                            <div>{status_pill(str(item.get('status', 'ACTIVE')))}</div>
                          </div>
                          <div class="ld-muted">{item.get('category')} — {item.get('productType')}</div>
                          <div style="margin:0.45rem 0;">{price_html}</div>
                          <div class="ld-muted">Caracteristiques : {attrs_text}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    st.divider()
    with st.expander("Administration : mettre a jour le prix d'un produit (Mutation GraphQL)"):
        with st.form("update_price_form"):
            p1, p2 = st.columns(2)
            target_id = p1.number_input("ID Produit", min_value=1, value=1, step=1)
            new_price_cents = p2.number_input("Nouveau prix (en centimes)", min_value=1, value=14900, step=100)
            submitted = st.form_submit_button("Appliquer le nouveau prix", use_container_width=True)

        if submitted:
            mut_res = client.query_catalog(
                UPDATE_PRICE_MUTATION,
                variables={"productId": int(target_id), "priceCents": int(new_price_cents)},
            )
            if mut_res.ok:
                updated = (mut_res.data or {}).get("data", {}).get("updateProductPrice", {})
                st.success(
                    f"Prix mis a jour pour {updated.get('name')} : {format_eur(int(updated.get('priceCents', 0)))}"
                )
            else:
                st.error(f"{mut_res.error_title} (HTTP {mut_res.status_code}) : {mut_res.error_detail}")
