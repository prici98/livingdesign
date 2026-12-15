"""Barre laterale de la boutique : profil client simule et panier interactif."""

import streamlit as st

from ..cart import (
    CartItem,
    cart_item_count,
    cart_total_cents,
    exceeds_payment_limit,
    remove_item,
    to_order_items_payload,
    update_quantity,
)
from ..client import StorefrontGatewayClient
from ..config import StorefrontConfig
from ..formatters import format_eur, format_order_status, safe_text

DEMO_SHOPPERS: list[tuple[str, int]] = [
    ("Camille Laurent", 1),
    ("Lucas Martin", 2),
    ("Emma Bernard", 3),
]


def render_cart_sidebar(client: StorefrontGatewayClient, config: StorefrontConfig) -> tuple[str, int]:
    """Affiche le selecteur de compte client et le panier, puis retourne (nom, customer_id)."""
    with st.sidebar:
        st.markdown("### Boutique LivingDesign")
        st.caption("Mobilier & decoration scandinave")

        shopper_names = [name for name, _ in DEMO_SHOPPERS]
        selected_name = st.selectbox("Compte client", shopper_names, index=0, key="sf_shopper")
        customer_id = dict(DEMO_SHOPPERS)[selected_name]

        st.divider()
        cart: dict[int, CartItem] = st.session_state.setdefault("sf_cart", {})
        count = cart_item_count(cart)
        st.markdown(f"#### Mon panier ({count})")

        if not cart:
            st.caption("Votre panier est vide. Ajoutez un meuble depuis la boutique pour commander.")
        else:
            for pid, item in list(cart.items()):
                st.markdown(
                    f"""
                    <div class="sf-cart-row">
                      <div style="font-weight:600;font-size:0.92rem;">{safe_text(item.name)}</div>
                      <div style="color:var(--sf-muted);font-size:0.82rem;">
                        {format_eur(item.unit_price_cents)} x {item.quantity}
                        = <strong>{format_eur(item.subtotal_cents)}</strong>
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                b_minus, b_plus, b_del = st.columns([1, 1, 1.4])
                if b_minus.button("−", key=f"cart_dec_{pid}", use_container_width=True):
                    st.session_state["sf_cart"] = update_quantity(cart, pid, -1)
                    st.rerun()
                if b_plus.button(
                    "+",
                    key=f"cart_inc_{pid}",
                    disabled=item.quantity >= item.max_available,
                    use_container_width=True,
                ):
                    st.session_state["sf_cart"] = update_quantity(cart, pid, 1)
                    st.rerun()
                if b_del.button("Retirer", key=f"cart_rm_{pid}", use_container_width=True):
                    st.session_state["sf_cart"] = remove_item(cart, pid)
                    st.rerun()

            total_cents = cart_total_cents(cart)
            st.markdown(
                f"""
                <div class="sf-summary-box">
                  <div class="sf-summary-row">
                    <span>Livraison standard</span><span>Offerte</span>
                  </div>
                  <div class="sf-summary-total">
                    <span>Total TTC</span><span>{format_eur(total_cents)}</span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if exceeds_payment_limit(cart):
                st.warning(
                    "Montant superieur au plafond carte (3 000,00 EUR). "
                    "Valider declenchera un refus paiement avec liberation automatique du stock (Saga)."
                )

            if st.button("Commander maintenant", type="primary", use_container_width=True, key="sf_checkout"):
                payload_items = to_order_items_payload(cart)
                with st.spinner("Validation de votre commande et paiement..."):
                    res = client.place_order(customer_id=customer_id, items=payload_items)

                # Invalide le cache stock pour refleter immediatement la mise a jour apres achat.
                st.session_state.pop("sf_stock_cache", None)

                if res.ok and isinstance(res.data, dict):
                    status = str(res.data.get("status", ""))
                    paid_total = format_eur(int(res.data.get("total_cents", total_cents) or 0))
                    if status == "PAID":
                        st.session_state["sf_cart"] = {}
                        st.session_state["sf_last_notice"] = (
                            "success",
                            f"Merci {selected_name} ! Votre commande ({paid_total}) est confirmee et payee. "
                            "Le stock a ete mis a jour et les evenements ont ete publies dans Kafka.",
                        )
                    else:
                        st.session_state["sf_last_notice"] = (
                            "warning",
                            f"Commande enregistree avec le statut : {format_order_status(status)} ({paid_total}). "
                            "Le stock reserve a ete automatiquement libere.",
                        )
                    st.rerun()
                else:
                    st.error(res.error_message or "Impossible de finaliser la commande.")

            if st.button("Vider le panier", use_container_width=True, key="sf_clear_cart"):
                st.session_state["sf_cart"] = {}
                st.rerun()

        st.divider()
        st.caption("Navigation equipe (demo)")
        st.link_button("Ouvrir le Back-Office (8501)", config.backoffice_url, use_container_width=True)

    return selected_name, customer_id
