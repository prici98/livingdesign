"""Barre laterale d'authentification JWT, suivi de session persistant et contexte RBAC."""

import streamlit as st
import streamlit.components.v1 as components

from ..api_client import GatewayClient
from ..auth_utils import ROLE_DESCRIPTIONS, format_remaining_ttl, format_role_label, has_any_role, inspect_session
from ..config import DashboardConfig
from ..formatters import safe_text
from ..session_store import DEFAULT_SESSION_TTL_SECONDS, SESSION_COOKIE_NAME, ServerSessionStore
from ..theme import status_pill

ASSIGNABLE_ROLES = ("analyst", "logistics", "catalog_manager", "admin")
ROLE_LABELS = {
    "analyst": "Analyste (lecture BI)",
    "logistics": "Logistique (entrepôts & stocks)",
    "catalog_manager": "Gestionnaire catalogue",
    "admin": "Administrateur (accès complet)",
}


@st.cache_resource
def _get_session_store() -> ServerSessionStore:
    """Retourne le registre partage de sessions opaques cote serveur."""
    return ServerSessionStore()


def _restore_session_from_cookie() -> None:
    """Restaure automatiquement la session apres un rafraichissement navigateur (F5)."""
    if st.session_state.get("access_token") or st.session_state.get("_logged_out_explicitly"):
        return
    # Gere l'absence eventuelle de st.context.cookies en environnement de test unitaire.
    try:
        sid = st.context.cookies.get(SESSION_COOKIE_NAME)
    except Exception:
        return

    stored = _get_session_store().get(sid)
    if stored is None:
        return

    st.session_state["session_id"] = sid
    st.session_state["access_token"] = stored.access_token
    st.session_state["user_email"] = stored.user_email
    if stored.refresh_token:
        st.session_state["refresh_token"] = stored.refresh_token


def _flush_pending_cookie_script() -> None:
    """Ecrit ou supprime le cookie opaque dans le navigateur sur le rendu suivant un login/logout."""
    action = st.session_state.pop("_pending_cookie_action", None)
    if not action:
        return
    if action == "set":
        sid = st.session_state.get("session_id", "")
        if sid:
            components.html(
                f"""
                <script>
                  window.parent.document.cookie =
                    "{SESSION_COOKIE_NAME}={sid}; path=/; SameSite=Lax; max-age={DEFAULT_SESSION_TTL_SECONDS}";
                </script>
                """,
                height=0,
            )
    elif action == "clear":
        components.html(
            f"""
            <script>
              window.parent.document.cookie =
                "{SESSION_COOKIE_NAME}=; path=/; SameSite=Lax; max-age=0";
            </script>
            """,
            height=0,
        )


def _persist_session(access_token: str, user_email: str, refresh_token: str | None = None) -> None:
    """Enregistre la session cote serveur et programme l'ecriture du cookie opaque."""
    store = _get_session_store()
    old_sid = st.session_state.get("session_id")
    if old_sid:
        store.delete(old_sid)
    new_sid = store.create(
        access_token=access_token,
        user_email=user_email,
        refresh_token=refresh_token,
    )
    st.session_state["session_id"] = new_sid
    st.session_state["access_token"] = access_token
    st.session_state["user_email"] = user_email
    if refresh_token:
        st.session_state["refresh_token"] = refresh_token
    else:
        st.session_state.pop("refresh_token", None)
    st.session_state.pop("_logged_out_explicitly", None)
    st.session_state["_pending_cookie_action"] = "set"


def _render_admin_user_panel(config: DashboardConfig, access_token: str) -> None:
    """Panneau reserve a l'admin pour creer des comptes collaborateurs et attribuer des roles."""
    with st.expander("Gestion des comptes"):
        st.caption("Créez un compte collaborateur et choisissez son profil d'accès.")
        with st.form("admin_create_user_form", clear_on_submit=True):
            new_email = st.text_input("E-mail collaborateur", placeholder="lea@livingdesign.example")
            new_password = st.text_input("Mot de passe (8 car. min.)", type="password", placeholder="••••••••")
            selected_roles = st.multiselect(
                "Profils d'accès",
                options=list(ASSIGNABLE_ROLES),
                default=["analyst"],
                format_func=lambda r: ROLE_LABELS.get(r, r),
            )
            submit_create = st.form_submit_button("Créer le compte", use_container_width=True, type="primary")

        if submit_create:
            cleaned = new_email.strip()
            if not cleaned or "@" not in cleaned:
                st.warning("Veuillez saisir une adresse e-mail valide.")
            elif len(new_password) < 8:
                st.warning("Le mot de passe doit contenir au moins 8 caractères.")
            elif not selected_roles:
                st.warning("Sélectionnez au moins un profil d'accès.")
            else:
                with st.spinner("Création du compte..."):
                    client = GatewayClient(
                        config.gateway_url,
                        access_token=access_token,
                        timeout_seconds=config.timeout_seconds,
                    )
                    res = client.create_user(email=cleaned, password=new_password, roles=list(selected_roles))
                if res.ok and isinstance(res.data, dict):
                    created_users: dict[str, int] = st.session_state.setdefault("admin_created_users", {})
                    if res.data.get("id") is not None:
                        created_users[cleaned] = int(res.data["id"])
                    roles_str = ", ".join(format_role_label(r) for r in (res.data.get("roles") or selected_roles))
                    st.success(f"Compte « {cleaned} » créé ({roles_str}).")
                elif res.status_code == 409:
                    st.warning("Un compte avec cette adresse e-mail existe déjà.")
                else:
                    st.error("Impossible de créer le compte pour le moment. Vérifiez les informations saisies.")

        created_users = st.session_state.get("admin_created_users") or {}
        if created_users:
            st.markdown("**Ajouter un profil à un compte créé**")
            with st.form("admin_assign_role_form"):
                target_email = st.selectbox("Compte", list(created_users.keys()))
                extra_role = st.selectbox(
                    "Profil à ajouter",
                    options=list(ASSIGNABLE_ROLES),
                    format_func=lambda r: ROLE_LABELS.get(r, r),
                )
                submit_role = st.form_submit_button("Attribuer ce profil", use_container_width=True)

            if submit_role:
                with st.spinner("Attribution du profil..."):
                    client = GatewayClient(
                        config.gateway_url,
                        access_token=access_token,
                        timeout_seconds=config.timeout_seconds,
                    )
                    role_res = client.assign_role(user_id=created_users[target_email], role=extra_role)
                if role_res.ok and isinstance(role_res.data, dict):
                    st.success(f"Profil « {format_role_label(extra_role)} » ajouté à « {target_email} ».")
                else:
                    st.error("Impossible d'attribuer ce profil pour le moment. Réessayez dans un instant.")


def render_auth_sidebar(config: DashboardConfig) -> str | None:
    """Affiche le panneau de connexion dans la barre laterale et retourne le jeton actif."""
    _restore_session_from_cookie()
    _flush_pending_cookie_script()

    with st.sidebar:
        st.markdown(
            """
            <div class="ld-sidebar-brand">
              <div class="ld-sidebar-logo">LD</div>
              <div>
                <div style="font-weight:700;font-size:1.05rem;line-height:1.15;">LivingDesign</div>
                <div class="ld-muted" style="font-size:0.78rem;">Pilotage e-commerce</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        token: str | None = st.session_state.get("access_token")
        session = inspect_session(token)

        if token and session is not None:
            email = st.session_state.get("user_email", "Utilisateur connecté")
            ttl_label = format_remaining_ttl(session.remaining_seconds)
            ttl_variant = (
                "EXPIRE"
                if session.is_expired
                else ("EXPIRE_BIENTOT" if (session.remaining_seconds or 999) < 180 else "FRAIS")
            )
            roles_html = (
                " ".join(status_pill(role, display_text=format_role_label(role)) for role in session.roles)
                if session.roles
                else status_pill("AUCUN_ROLE", display_text="Aucun profil")
            )

            st.markdown(
                f"""
                <div class="ld-session-box">
                  <div class="ld-muted" style="font-size:0.74rem;text-transform:uppercase;letter-spacing:0.04em;">
                    Session active
                  </div>
                  <div style="font-weight:600;margin:0.2rem 0 0.45rem 0;word-break:break-word;">
                    {safe_text(email)}
                  </div>
                  <div style="margin-bottom:0.45rem;">{roles_html}</div>
                  <div>{status_pill(ttl_variant, display_text=ttl_label)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if session.is_expired:
                st.warning("Votre session a expiré. Renouvelez-la ou reconnectez-vous pour continuer.")

            if session.roles:
                primary_desc = ROLE_DESCRIPTIONS.get(session.roles[0])
                if primary_desc:
                    st.caption(primary_desc)

            refresh_tok = st.session_state.get("refresh_token")
            if refresh_tok and st.button("Renouveler la session", use_container_width=True):
                with st.spinner("Renouvellement de votre session..."):
                    client = GatewayClient(config.gateway_url, timeout_seconds=config.timeout_seconds)
                    ref_res = client.refresh_session(refresh_tok)
                if ref_res.ok and isinstance(ref_res.data, dict) and ref_res.data.get("access_token"):
                    new_access = ref_res.data["access_token"]
                    new_refresh = ref_res.data.get("refresh_token", refresh_tok)
                    st.session_state["access_token"] = new_access
                    st.session_state["refresh_token"] = new_refresh
                    sid = st.session_state.get("session_id")
                    if sid:
                        _get_session_store().update(sid, access_token=new_access, refresh_token=new_refresh)
                    st.session_state["_pending_cookie_action"] = "set"
                    st.toast("Session renouvelée.")
                    st.rerun()
                else:
                    st.error("Impossible de renouveler votre session. Veuillez vous reconnecter.")

            if st.button("Se déconnecter", use_container_width=True):
                _get_session_store().delete(st.session_state.pop("session_id", None))
                st.session_state.pop("access_token", None)
                st.session_state.pop("refresh_token", None)
                st.session_state.pop("user_email", None)
                st.session_state["_logged_out_explicitly"] = True
                st.session_state["_pending_cookie_action"] = "clear"
                st.rerun()

            if has_any_role(session, {"admin"}):
                st.divider()
                _render_admin_user_panel(config, token)
        else:
            st.markdown("**Connexion**")
            st.caption("Connectez-vous avec votre compte professionnel pour accéder à votre espace.")
            with st.form("login_form", clear_on_submit=False):
                email_input = st.text_input("Adresse e-mail", placeholder="prenom@livingdesign.example")
                password_input = st.text_input("Mot de passe", type="password", placeholder="••••••••")
                submitted = st.form_submit_button("Se connecter", use_container_width=True, type="primary")

            if submitted:
                cleaned_email = email_input.strip()
                if not cleaned_email or not password_input:
                    st.warning("Veuillez renseigner votre adresse e-mail et votre mot de passe.")
                else:
                    with st.spinner("Connexion en cours..."):
                        client = GatewayClient(config.gateway_url, timeout_seconds=config.timeout_seconds)
                        res = client.login(cleaned_email, password_input)
                    if res.ok and isinstance(res.data, dict) and res.data.get("access_token"):
                        _persist_session(
                            access_token=res.data["access_token"],
                            user_email=cleaned_email,
                            refresh_token=res.data.get("refresh_token"),
                        )
                        st.toast("Connexion réussie.")
                        st.rerun()
                    elif res.status_code in (401, 403):
                        st.error("Identifiants invalides. Vérifiez votre e-mail et votre mot de passe.")
                    else:
                        st.error("Le service de connexion est momentanément indisponible. Réessayez dans un instant.")

    return st.session_state.get("access_token")
