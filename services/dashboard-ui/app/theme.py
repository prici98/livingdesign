"""Design System LivingDesign : tokens scandinaves, typographie, accessibilite et micro-interactions."""

import streamlit as st

from .formatters import format_eur, safe_text

CUSTOM_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

  :root {
    --ld-bg: #F8F7F4;
    --ld-surface: #FFFFFF;
    --ld-surface-subtle: #F3F1EC;
    --ld-ink: #16202A;
    --ld-ink-secondary: #334155;
    --ld-muted: #5C6B7A;
    --ld-border: #E5E2DA;
    --ld-border-strong: #D3CEC2;
    --ld-accent: #1E3A5F;
    --ld-accent-hover: #162C49;
    --ld-accent-soft: #EBF1F7;
    --ld-oak: #A47551;

    --ld-success-bg: #E6F6EC;
    --ld-success-fg: #14532D;
    --ld-success-bar: #16A34A;
    --ld-warn-bg: #FEF3C7;
    --ld-warn-fg: #78350F;
    --ld-warn-bar: #D97706;
    --ld-danger-bg: #FEE2E2;
    --ld-danger-fg: #7F1D1D;
    --ld-danger-bar: #DC2626;
    --ld-info-bg: #E0F2FE;
    --ld-info-fg: #0C4A6E;

    --ld-radius-sm: 8px;
    --ld-radius-md: 12px;
    --ld-radius-lg: 16px;
    --ld-shadow-sm: 0 1px 2px rgba(22, 32, 42, 0.05);
    --ld-shadow-md: 0 4px 14px rgba(22, 32, 42, 0.07);
    --ld-transition: 160ms cubic-bezier(0.2, 0.8, 0.2, 1);
  }

  html, body, .stApp, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  }

  .stApp {
    background-color: var(--ld-bg);
    color: var(--ld-ink);
  }

  /* Masque le bouton natif "Deploy" de Streamlit pour un rendu applicatif epure */
  .stAppDeployButton,
  [data-testid="stDeployButton"] {
    display: none !important;
  }

  .block-container {
    padding-top: 1.5rem;
    padding-bottom: 3rem;
    max-width: 1380px;
  }

  /* Barre laterale scandinave */
  [data-testid="stSidebar"] {
    background-color: var(--ld-surface);
    border-right: 1px solid var(--ld-border);
  }

  [data-testid="stSidebar"] .block-container {
    padding-top: 1.25rem;
  }

  /* En-tete principal */
  .ld-hero {
    background: linear-gradient(135deg, #1E3A5F 0%, #264A76 62%, #2F5A8E 100%);
    color: #FFFFFF;
    border-radius: var(--ld-radius-lg);
    padding: 1.35rem 1.65rem;
    margin-bottom: 1.25rem;
    box-shadow: var(--ld-shadow-md);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
  }

  .ld-hero-brand {
    display: flex;
    align-items: center;
    gap: 0.9rem;
  }

  .ld-monogram {
    width: 44px;
    height: 44px;
    border-radius: 11px;
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.24);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 1rem;
    letter-spacing: 0.04em;
    color: #FFFFFF;
    flex-shrink: 0;
  }

  .ld-hero h1 {
    font-size: 1.45rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #FFFFFF;
    margin: 0;
    line-height: 1.2;
  }

  .ld-hero p {
    color: rgba(255, 255, 255, 0.84);
    margin: 0.2rem 0 0 0;
    font-size: 0.9rem;
  }

  .ld-hero-meta {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }

  .ld-hero-badge {
    background: rgba(255, 255, 255, 0.15);
    border: 1px solid rgba(255, 255, 255, 0.25);
    color: #FFFFFF;
    padding: 0.28rem 0.72rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    letter-spacing: 0.01em;
  }

  /* Navigation segmentee native harmonisee */
  [data-testid="stButtonGroup"] {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-md);
    padding: 0.25rem;
    box-shadow: var(--ld-shadow-sm);
    margin-bottom: 0.75rem;
  }

  [data-testid="stButtonGroup"] button[aria-pressed="true"],
  [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] {
    background-color: var(--ld-accent) !important;
    border-color: var(--ld-accent) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
  }

  [data-testid="stButtonGroup"] button[aria-pressed="true"] *,
  [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] * {
    color: #FFFFFF !important;
  }

  /* En-tete de section */
  .ld-section-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 0.75rem;
    margin: 0.25rem 0 1rem 0;
    padding-bottom: 0.65rem;
    border-bottom: 1px solid var(--ld-border);
    flex-wrap: wrap;
  }

  .ld-section-title {
    font-size: 1.2rem;
    font-weight: 700;
    letter-spacing: -0.015em;
    color: var(--ld-ink);
    margin: 0;
  }

  .ld-section-subtitle {
    font-size: 0.87rem;
    color: var(--ld-muted);
    margin: 0.2rem 0 0 0;
  }

  /* Cartes KPI natives Streamlit harmonisees (hauteur uniforme) */
  [data-testid="stMetric"] {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-md);
    padding: 0.9rem 1.05rem;
    min-height: 112px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: var(--ld-shadow-sm);
    transition: border-color var(--ld-transition), box-shadow var(--ld-transition);
  }

  [data-testid="stMetric"]:hover {
    border-color: var(--ld-border-strong);
    box-shadow: var(--ld-shadow-md);
  }

  [data-testid="stMetricLabel"] {
    color: var(--ld-muted);
    font-size: 0.8rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }

  [data-testid="stMetricValue"] {
    color: var(--ld-ink);
    font-size: 1.5rem;
    font-weight: 700;
    letter-spacing: -0.02em;
  }

  /* Cartes personnalisees */
  .ld-card {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-md);
    padding: 1rem 1.2rem;
    margin-bottom: 0.8rem;
    box-shadow: var(--ld-shadow-sm);
    transition: border-color var(--ld-transition), box-shadow var(--ld-transition), transform var(--ld-transition);
  }

  .ld-card:hover {
    border-color: var(--ld-border-strong);
    box-shadow: var(--ld-shadow-md);
    transform: translateY(-1px);
  }

  .ld-card-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 0.75rem;
  }

  .ld-card-title {
    font-size: 0.98rem;
    font-weight: 600;
    color: var(--ld-ink);
    margin-bottom: 0.25rem;
    line-height: 1.35;
  }

  .ld-muted {
    color: var(--ld-muted);
    font-size: 0.84rem;
    line-height: 1.45;
  }

  .ld-price-row {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    margin: 0.5rem 0;
    flex-wrap: wrap;
  }

  .ld-price-main {
    font-size: 1.12rem;
    font-weight: 700;
    color: var(--ld-accent);
  }

  .ld-price-old {
    font-size: 0.85rem;
    color: var(--ld-muted);
    text-decoration: line-through;
  }

  /* Badges et puces */
  .ld-pill {
    display: inline-flex;
    align-items: center;
    padding: 0.18rem 0.62rem;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    white-space: nowrap;
  }

  .ld-pill-success { background: var(--ld-success-bg); color: var(--ld-success-fg); }
  .ld-pill-warn    { background: var(--ld-warn-bg);    color: var(--ld-warn-fg); }
  .ld-pill-danger  { background: var(--ld-danger-bg);  color: var(--ld-danger-fg); }
  .ld-pill-info    { background: var(--ld-info-bg);    color: var(--ld-info-fg); }

  .ld-chip-group {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.45rem;
  }

  .ld-chip {
    background: var(--ld-surface-subtle);
    border: 1px solid var(--ld-border);
    color: var(--ld-ink-secondary);
    border-radius: 6px;
    padding: 0.14rem 0.5rem;
    font-size: 0.76rem;
    font-weight: 500;
  }

  /* Barre de progression semantique */
  .ld-progress-track {
    width: 100%;
    height: 8px;
    background: var(--ld-surface-subtle);
    border-radius: 999px;
    overflow: hidden;
    margin-top: 0.65rem;
  }

  .ld-progress-fill {
    height: 100%;
    border-radius: 999px;
    transition: width 260ms ease;
  }

  .ld-progress-success { background: var(--ld-success-bar); }
  .ld-progress-warn    { background: var(--ld-warn-bar); }
  .ld-progress-danger  { background: var(--ld-danger-bar); }

  /* Etat vide structure */
  .ld-empty-state {
    background: var(--ld-surface);
    border: 1px dashed var(--ld-border-strong);
    border-radius: var(--ld-radius-md);
    padding: 1.75rem 1.5rem;
    text-align: center;
    margin: 0.75rem 0;
  }

  .ld-empty-title {
    font-size: 1rem;
    font-weight: 600;
    color: var(--ld-ink);
    margin-bottom: 0.3rem;
  }

  .ld-empty-desc {
    font-size: 0.88rem;
    color: var(--ld-muted);
    max-width: 520px;
    margin: 0 auto;
  }

  /* Carte session dans la sidebar */
  .ld-sidebar-brand {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    margin-bottom: 0.35rem;
  }

  .ld-sidebar-logo {
    width: 34px;
    height: 34px;
    border-radius: 9px;
    background: var(--ld-accent);
    color: #FFFFFF;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 0.85rem;
    letter-spacing: 0.04em;
  }

  .ld-session-box {
    background: var(--ld-surface-subtle);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-sm);
    padding: 0.8rem 0.9rem;
    margin-bottom: 0.75rem;
  }

  /* Formulaires et champs de saisie epures (supprime le chevauchement "Press Enter to submit") */
  [data-testid="InputInstructions"] {
    display: none !important;
  }

  [data-testid="stForm"] {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-md);
    padding: 1.1rem 1.2rem;
    box-shadow: var(--ld-shadow-sm);
  }

  [data-testid="stSidebar"] [data-testid="stForm"] {
    padding: 0.9rem 0.95rem;
    box-shadow: none;
    background: var(--ld-surface-subtle);
  }

  [data-baseweb="input"],
  [data-baseweb="textarea"],
  [data-baseweb="select"] > div {
    background-color: var(--ld-surface) !important;
    border: 1px solid var(--ld-border-strong) !important;
    border-radius: var(--ld-radius-sm) !important;
    transition: border-color var(--ld-transition), box-shadow var(--ld-transition) !important;
  }

  [data-baseweb="input"]:focus-within,
  [data-baseweb="textarea"]:focus-within,
  [data-baseweb="select"] > div:focus-within {
    border-color: var(--ld-accent) !important;
    box-shadow: 0 0 0 2px rgba(30, 58, 95, 0.14) !important;
  }

  [data-baseweb="base-input"] {
    background-color: transparent !important;
  }

  /* Boutons et focus WCAG */
  .stButton > button, .stFormSubmitButton > button {
    border-radius: var(--ld-radius-sm);
    font-weight: 600;
    transition: background-color var(--ld-transition), border-color var(--ld-transition);
  }

  button[kind="primary"],
  button[kind="primaryFormSubmit"],
  [data-testid="stBaseButton-primary"],
  [data-testid="stBaseButton-primaryFormSubmit"] {
    background-color: var(--ld-accent) !important;
    border-color: var(--ld-accent) !important;
    color: #FFFFFF !important;
  }

  button[kind="primary"]:hover,
  button[kind="primaryFormSubmit"]:hover,
  [data-testid="stBaseButton-primary"]:hover,
  [data-testid="stBaseButton-primaryFormSubmit"]:hover {
    background-color: var(--ld-accent-hover) !important;
    border-color: var(--ld-accent-hover) !important;
    color: #FFFFFF !important;
  }

  .stButton > button:focus-visible,
  .stFormSubmitButton > button:focus-visible {
    outline: 2px solid var(--ld-accent) !important;
    outline-offset: 2px !important;
  }

  /* Interface Assistant IA (bulles de conversation & champ chat) */
  [data-testid="stChatMessage"] {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: var(--ld-radius-md);
    padding: 0.95rem 1.15rem;
    margin-bottom: 0.75rem;
    box-shadow: var(--ld-shadow-sm);
  }

  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
    background: var(--ld-accent-soft);
    border-color: #CBD9E8;
  }

  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
    border-left: 3px solid var(--ld-accent);
  }

  [data-testid="stChatInput"] > div {
    border-radius: var(--ld-radius-md) !important;
    border: 1px solid var(--ld-border-strong) !important;
    background: var(--ld-surface) !important;
    box-shadow: var(--ld-shadow-sm);
  }

  [data-testid="stChatInput"] > div:focus-within {
    border-color: var(--ld-accent) !important;
    box-shadow: 0 0 0 2px rgba(30, 58, 95, 0.14) !important;
  }

  .ld-ai-welcome {
    background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
    border: 1px solid var(--ld-border);
    border-top: 3px solid var(--ld-accent);
    border-radius: var(--ld-radius-lg);
    padding: 1.65rem 1.85rem;
    margin: 0.4rem 0 1.1rem 0;
    box-shadow: var(--ld-shadow-sm);
  }

  .ld-ai-mini-card {
    background: var(--ld-surface-subtle);
    border: 1px solid var(--ld-border);
    border-radius: 10px;
    padding: 0.65rem 0.85rem;
    margin-bottom: 0.5rem;
  }

  .ld-ai-footer {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    margin-top: 0.65rem;
    padding-top: 0.55rem;
    border-top: 1px solid var(--ld-border);
    font-size: 0.78rem;
    color: var(--ld-muted);
  }

  /* Responsive mobile et tablette */
  @media (max-width: 768px) {
    .block-container {
      padding-left: 1rem;
      padding-right: 1rem;
    }

    .ld-hero {
      padding: 1rem 1.15rem;
    }

    .ld-hero h1 {
      font-size: 1.2rem;
    }

    .ld-card-row {
      flex-direction: column;
      align-items: flex-start;
    }
  }
</style>
"""


def inject_theme() -> None:
    """Injecte la feuille de style LivingDesign dans la page Streamlit."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def status_pill(label: str, *, display_text: str | None = None) -> str:
    """Retourne un badge HTML echappe et colore selon la semantique metier du statut."""
    upper = label.upper()
    if upper in {"PAID", "DELIVERED", "ACTIVE", "HEALTHY", "NORMAL", "OK", "FRAIS"}:
        variant = "ld-pill-success"
    elif upper in {"PENDING", "PREPARING", "SHIPPED", "SATURATION_PROCHE", "WARNING", "RBAC_ACTIF", "EXPIRE_BIENTOT"}:
        variant = "ld-pill-warn"
    elif upper in {"PAYMENT_FAILED", "CANCELLED", "INACTIVE", "DEGRADED", "CRITICAL", "DOWN", "EXPIRE"}:
        variant = "ld-pill-danger"
    else:
        variant = "ld-pill-info"
    text = safe_text(display_text if display_text is not None else label)
    return f'<span class="ld-pill {variant}">{text}</span>'


__all__ = ["CUSTOM_CSS", "format_eur", "inject_theme", "status_pill"]
