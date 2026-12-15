"""Identite visuelle editoriale de la boutique client LivingDesign (scandinave chaleureux)."""

import streamlit as st

from .formatters import safe_text

STOREFRONT_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

  :root {
    --sf-bg: #FAF8F5;
    --sf-surface: #FFFFFF;
    --sf-subtle: #F3EFE9;
    --sf-ink: #1C2629;
    --sf-muted: #5F6C72;
    --sf-border: #E6E0D6;
    --sf-border-strong: #D2C9BA;
    --sf-primary: #1C3D3A;
    --sf-primary-hover: #142E2C;
    --sf-terra: #B5653B;
    --sf-ok-bg: #E6F6EC;
    --sf-ok-fg: #14532D;
    --sf-warn-bg: #FEF3C7;
    --sf-warn-fg: #78350F;
    --sf-danger-bg: #FEE2E2;
    --sf-danger-fg: #7F1D1D;
    --sf-radius: 14px;
    --sf-shadow: 0 2px 10px rgba(28, 38, 41, 0.05);
    --sf-shadow-hover: 0 8px 22px rgba(28, 38, 41, 0.09);
  }

  html, body, .stApp, [class*="css"] {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  }

  .stApp {
    background-color: var(--sf-bg);
    color: var(--sf-ink);
  }

  .stAppDeployButton,
  [data-testid="stDeployButton"],
  [data-testid="InputInstructions"] {
    display: none !important;
  }

  .block-container {
    padding-top: 1.4rem;
    padding-bottom: 3rem;
    max-width: 1360px;
  }

  [data-testid="stSidebar"] {
    background-color: var(--sf-surface);
    border-right: 1px solid var(--sf-border);
  }

  /* Banniere boutique */
  .sf-hero {
    background: linear-gradient(135deg, #1C3D3A 0%, #27534E 65%, #346962 100%);
    color: #FFFFFF;
    border-radius: 18px;
    padding: 1.65rem 2rem;
    margin-bottom: 1.25rem;
    box-shadow: var(--sf-shadow-hover);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
  }

  .sf-hero-kicker {
    font-size: 0.74rem;
    text-transform: uppercase;
    letter-spacing: 0.12em;
    color: rgba(255, 255, 255, 0.78);
    font-weight: 600;
    margin-bottom: 0.25rem;
  }

  .sf-hero h1 {
    margin: 0;
    font-size: 1.65rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #FFFFFF;
  }

  .sf-hero p {
    margin: 0.3rem 0 0 0;
    font-size: 0.92rem;
    color: rgba(255, 255, 255, 0.86);
  }

  .sf-hero-pill {
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 999px;
    padding: 0.32rem 0.85rem;
    font-size: 0.8rem;
    font-weight: 600;
    color: #FFFFFF;
  }

  /* Navigation segmentee */
  [data-testid="stButtonGroup"] {
    background: var(--sf-surface);
    border: 1px solid var(--sf-border);
    border-radius: 12px;
    padding: 0.25rem;
    margin-bottom: 1rem;
  }

  [data-testid="stButtonGroup"] button[aria-pressed="true"],
  [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] {
    background-color: var(--sf-primary) !important;
    border-color: var(--sf-primary) !important;
    color: #FFFFFF !important;
  }

  [data-testid="stButtonGroup"] button[aria-pressed="true"] *,
  [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] * {
    color: #FFFFFF !important;
  }

  /* Carte produit boutique */
  .sf-card {
    background: var(--sf-surface);
    border: 1px solid var(--sf-border);
    border-radius: var(--sf-radius);
    padding: 1.1rem 1.2rem;
    margin-bottom: 0.65rem;
    min-height: 218px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    box-shadow: var(--sf-shadow);
    transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
  }

  .sf-card:hover {
    transform: translateY(-2px);
    box-shadow: var(--sf-shadow-hover);
    border-color: var(--sf-border-strong);
  }

  .sf-cat {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--sf-terra);
    margin-bottom: 0.2rem;
  }

  .sf-title {
    font-size: 1.08rem;
    font-weight: 700;
    color: var(--sf-ink);
    line-height: 1.25;
  }

  .sf-subtitle {
    font-size: 0.84rem;
    color: var(--sf-muted);
    margin-top: 0.15rem;
  }

  .sf-desc {
    font-size: 0.83rem;
    color: var(--sf-muted);
    margin: 0.55rem 0;
    line-height: 1.45;
  }

  .sf-price-row {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    flex-wrap: wrap;
    margin-top: 0.5rem;
  }

  .sf-price {
    font-size: 1.18rem;
    font-weight: 700;
    color: var(--sf-primary);
  }

  .sf-old-price {
    font-size: 0.85rem;
    color: var(--sf-muted);
    text-decoration: line-through;
  }

  .sf-badge {
    display: inline-flex;
    align-items: center;
    padding: 0.16rem 0.58rem;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    text-transform: uppercase;
  }

  .sf-badge-ok     { background: var(--sf-ok-bg);     color: var(--sf-ok-fg); }
  .sf-badge-warn   { background: var(--sf-warn-bg);   color: var(--sf-warn-fg); }
  .sf-badge-danger { background: var(--sf-danger-bg); color: var(--sf-danger-fg); }
  .sf-badge-promo  { background: #FDE8DC;             color: #9A3412; }

  /* Panier */
  .sf-cart-row {
    background: var(--sf-subtle);
    border: 1px solid var(--sf-border);
    border-radius: 10px;
    padding: 0.65rem 0.8rem;
    margin-bottom: 0.45rem;
  }

  .sf-summary-box {
    background: var(--sf-surface);
    border: 1px solid var(--sf-border-strong);
    border-radius: 10px;
    padding: 0.7rem 0.85rem;
    margin: 0.6rem 0;
  }

  .sf-summary-row {
    display: flex;
    justify-content: space-between;
    font-size: 0.84rem;
    color: var(--sf-muted);
  }

  .sf-summary-total {
    display: flex;
    justify-content: space-between;
    font-size: 1rem;
    font-weight: 700;
    margin-top: 0.35rem;
    color: var(--sf-ink);
  }

  .sf-order-card {
    background: var(--sf-surface);
    border: 1px solid var(--sf-border);
    border-radius: var(--sf-radius);
    padding: 1rem 1.2rem;
    margin-bottom: 0.75rem;
    box-shadow: var(--sf-shadow);
  }

  /* Boutons primaires vert foret */
  button[kind="primary"],
  button[kind="primaryFormSubmit"],
  [data-testid="stBaseButton-primary"],
  [data-testid="stBaseButton-primaryFormSubmit"] {
    background-color: var(--sf-primary) !important;
    border-color: var(--sf-primary) !important;
    color: #FFFFFF !important;
  }

  button[kind="primary"]:hover,
  button[kind="primaryFormSubmit"]:hover,
  [data-testid="stBaseButton-primary"]:hover,
  [data-testid="stBaseButton-primaryFormSubmit"]:hover {
    background-color: var(--sf-primary-hover) !important;
    border-color: var(--sf-primary-hover) !important;
    color: #FFFFFF !important;
  }

  [data-baseweb="input"],
  [data-baseweb="select"] > div {
    background-color: var(--sf-surface) !important;
    border: 1px solid var(--sf-border-strong) !important;
    border-radius: 8px !important;
  }

  [data-baseweb="input"]:focus-within,
  [data-baseweb="select"] > div:focus-within {
    border-color: var(--sf-primary) !important;
    box-shadow: 0 0 0 2px rgba(28, 61, 58, 0.14) !important;
  }
</style>
"""


def inject_storefront_theme() -> None:
    """Injecte la feuille de style editoriale de la boutique client."""
    st.markdown(STOREFRONT_CSS, unsafe_allow_html=True)


def badge_html(text: str, variant: str = "ok") -> str:
    """Retourne un badge HTML echappe (ok, warn, danger, promo)."""
    cls = {
        "ok": "sf-badge-ok",
        "warn": "sf-badge-warn",
        "danger": "sf-badge-danger",
        "promo": "sf-badge-promo",
    }.get(variant, "sf-badge-ok")
    return f'<span class="sf-badge {cls}">{safe_text(text)}</span>'
