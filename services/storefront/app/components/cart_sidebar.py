"""Barre laterale de la boutique : connexion client JWT et panier interactif."""

import streamlit as st

from ..auth_session import CustomerSession, build_customer_session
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
from ..formatters import format_eur, format_order_status, safe_text
from ..session_sync import logout_storefront_session, persist_storefront_state


def _render_customer_auth_box(client: StorefrontGatewayClient) -> CustomerSession | None:
    """Affiche l'etat de connexion client ou le formulaire d'identification."""
    session: CustomerSession | None = st.session_state.get("sf_auth_session")
    if session is not None and session.is_expired:
        logout_storefront_session()
        st.warning("Votre session a expiré. Reconnectez-vous pour finaliser votre commande.")
        session = None

    if session is not None:
        st.markdown(
            f"""
            <div class="sf-cart-row" style="border-left:3px solid var(--sf-sage);">
              <div style="font-size:0.74rem;color:var(--sf-muted);text-transform:uppercase;letter-spacing:0.04em;">
                Compte connecté
              </div>
              <div style="font-weight:600;font-size:0.9rem;word-break:break-word;margin-top:0.1rem;">
                {safe_text(session.email)}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Se déconnecter", key="sf_logout", use_container_width=True):
            logout_storefront_session()
            st.rerun()
        return session

    st.info("Parcourez librement la boutique. Connectez-vous pour commander ou suivre vos achats.")
    with st.form("sf_customer_login", clear_on_submit=False):
        email = st.text_input("Adresse e-mail", placeholder="votre.email@exemple.fr")
        password = st.text_input("Mot de passe", type="password", placeholder="Votre mot de passe")
        submitted = st.form_submit_button("Se connecter", type="primary", use_container_width=True)

    if submitted:
        if not email.strip() or not password:
            st.error("Veuillez renseigner votre adresse e-mail et votre mot de passe.")
            return None
        with st.spinner("Connexion en cours..."):
            res = client.login(email=email, password=password)
        if res.ok and isinstance(res.data, dict) and res.data.get("access_token"):
            new_session = build_customer_session(
                email=email.strip(),
                access_token=str(res.data["access_token"]),
                refresh_token=str(res.data.get("refresh_token", "")),
                expires_in=int(res.data.get("expires_in", 900) or 900),
            )
            st.session_state["sf_auth_session"] = new_session
            persist_storefront_state()
            st.rerun()
        else:
            st.error(res.error_message or "Adresse e-mail ou mot de passe incorrect.")
    return None


def render_cart_sidebar(client: StorefrontGatewayClient) -> CustomerSession | None:
    """Affiche l'espace compte client et le panier, puis retourne la session active."""
    with st.sidebar:
        st.markdown("### Boutique LivingDesign")
        st.caption("Mobilier & décoration scandinave")

        session = _render_customer_auth_box(client)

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
                    persist_storefront_state()
                    st.rerun()
                if b_plus.button(
                    "+",
                    key=f"cart_inc_{pid}",
                    disabled=item.quantity >= item.max_available,
                    use_container_width=True,
                ):
                    st.session_state["sf_cart"] = update_quantity(cart, pid, 1)
                    persist_storefront_state()
                    st.rerun()
                if b_del.button("Retirer", key=f"cart_rm_{pid}", use_container_width=True):
                    st.session_state["sf_cart"] = remove_item(cart, pid)
                    persist_storefront_state()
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
                    "Le montant dépasse le plafond de paiement par carte (3 000,00 EUR). "
                    "Votre paiement ne pourra pas être validé et vos articles resteront disponibles."
                )

            if session is None:
                st.warning("Connectez-vous ci-dessus avec votre compte client pour passer commande.")
            elif session.customer_id is None and "admin" not in session.roles:
                st.warning(
                    "Ce compte ne permet pas de passer commande. "
                    "Connectez-vous avec un compte client pour finaliser votre achat."
                )
            else:
                target_customer_id = session.customer_id if session.customer_id is not None else 1
                if st.button("Commander maintenant", type="primary", use_container_width=True, key="sf_checkout"):
                    payload_items = to_order_items_payload(cart)
                    with st.spinner("Validation de votre commande et du paiement..."):
                        res = client.place_order(
                            customer_id=target_customer_id,
                            items=payload_items,
                            access_token=session.access_token,
                        )

                    # Invalide le cache stock pour refleter immediatement la mise a jour apres achat.
                    st.session_state.pop("sf_stock_cache", None)

                    if res.ok and isinstance(res.data, dict):
                        order_status = str(res.data.get("status", ""))
                        paid_total = format_eur(int(res.data.get("total_cents", total_cents) or 0))
                        if order_status == "PAID":
                            st.session_state["sf_cart"] = {}
                            persist_storefront_state()
                            st.session_state["sf_last_notice"] = (
                                "success",
                                f"Merci ! Votre commande ({paid_total}) est confirmée et payée. "
                                "Vous pouvez suivre son avancement dans l'onglet Mes commandes.",
                            )
                        else:
                            st.session_state["sf_last_notice"] = (
                                "warning",
                                f"Votre paiement n'a pas pu être validé ({paid_total} — "
                                f"{format_order_status(order_status)}). Vous n'avez pas été débité "
                                "et les articles restent disponibles.",
                            )
                        st.rerun()
                    else:
                        st.error(
                            res.error_message
                            or "Impossible de finaliser votre commande pour le moment. Réessayez dans un instant."
                        )

            if st.button("Vider le panier", use_container_width=True, key="sf_clear_cart"):
                st.session_state["sf_cart"] = {}
                persist_storefront_state()
                st.rerun()

    return session
