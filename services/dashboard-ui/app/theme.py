"""Identite visuelle LivingDesign (design scandinave epure, typographie nette, badges d'etat)."""

import streamlit as st

CUSTOM_CSS = """
<style>
  :root {
    --ld-bg: #FAF9F6;
    --ld-surface: #FFFFFF;
    --ld-ink: #1E293B;
    --ld-muted: #64748B;
    --ld-border: #E2E8F0;
    --ld-accent: #1E3A5F;
    --ld-success-bg: #DCFCE7;
    --ld-success-fg: #166534;
    --ld-warn-bg: #FEF3C7;
    --ld-warn-fg: #92400E;
    --ld-danger-bg: #FEE2E2;
    --ld-danger-fg: #991B1B;
    --ld-info-bg: #E0F2FE;
    --ld-info-fg: #075985;
  }

  .stApp {
    background-color: var(--ld-bg);
    color: var(--ld-ink);
  }

  .ld-header {
    padding: 0.75rem 0 1.25rem 0;
    border-bottom: 1px solid var(--ld-border);
    margin-bottom: 1.25rem;
  }

  .ld-header h1 {
    font-size: 1.75rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--ld-ink);
    margin: 0;
  }

  .ld-header p {
    color: var(--ld-muted);
    margin: 0.25rem 0 0 0;
    font-size: 0.95rem;
  }

  .ld-card {
    background: var(--ld-surface);
    border: 1px solid var(--ld-border);
    border-radius: 10px;
    padding: 1rem 1.25rem;
    margin-bottom: 0.85rem;
  }

  .ld-card-title {
    font-size: 1rem;
    font-weight: 600;
    color: var(--ld-ink);
    margin-bottom: 0.35rem;
  }

  .ld-muted {
    color: var(--ld-muted);
    font-size: 0.85rem;
  }

  .ld-pill {
    display: inline-block;
    padding: 0.18rem 0.6rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    letter-spacing: 0.02em;
    text-transform: uppercase;
  }

  .ld-pill-success { background: var(--ld-success-bg); color: var(--ld-success-fg); }
  .ld-pill-warn    { background: var(--ld-warn-bg);    color: var(--ld-warn-fg); }
  .ld-pill-danger  { background: var(--ld-danger-bg);  color: var(--ld-danger-fg); }
  .ld-pill-info    { background: var(--ld-info-bg);    color: var(--ld-info-fg); }
</style>
"""


def inject_theme() -> None:
    """Injecte la feuille de style LivingDesign dans la page Streamlit."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def format_eur(amount_cents: int) -> str:
    """Formate un montant en centimes entiers en euros lisibles (ex. 14900 -> '149,00 EUR')."""
    euros = amount_cents / 100.0
    return f"{euros:,.2f} EUR".replace(",", " ").replace(".", ",")


def status_pill(label: str) -> str:
    """Retourne un badge HTML colore selon la semantique metier du statut."""
    upper = label.upper()
    if upper in {"PAID", "DELIVERED", "ACTIVE", "HEALTHY", "NORMAL", "OK"}:
        variant = "ld-pill-success"
    elif upper in {"PENDING", "PREPARING", "SHIPPED", "SATURATION_PROCHE", "WARNING"}:
        variant = "ld-pill-warn"
    elif upper in {"PAYMENT_FAILED", "CANCELLED", "INACTIVE", "DEGRADED", "CRITICAL", "DOWN"}:
        variant = "ld-pill-danger"
    else:
        variant = "ld-pill-info"
    return f'<span class="ld-pill {variant}">{label}</span>'
