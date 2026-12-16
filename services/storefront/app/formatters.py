"""Fonctions pures de formatage et d'echappement HTML (XSS-safe) pour la boutique."""

from datetime import datetime
from html import escape

CATEGORY_LABELS: dict[str, str] = {
    "ALL": "Toute la collection",
    "CANAPES_FAUTEUILS": "Canapés & Fauteuils",
    "TABLES_CHAISES": "Tables & Chaises",
    "LUMINAIRES": "Luminaires",
    "LITS_LITERIE": "Lits & Literie",
    "RANGEMENT": "Rangement",
    "DECORATION": "Décoration",
    "TEXTILES": "Textiles",
    "CUISINE_ARTS_TABLE": "Cuisine & Arts de la table",
    "AUTRES": "Autres",
}

ORDER_STATUS_LABELS: dict[str, str] = {
    "PAID": "Confirmée et payée",
    "PENDING": "En cours de validation",
    "PREPARING": "En préparation",
    "SHIPPED": "Expédiée",
    "DELIVERED": "Livrée",
    "PAYMENT_FAILED": "Paiement refusé",
    "CANCELLED": "Annulée",
}


def safe_text(value: object, fallback: str = "") -> str:
    """Echappe toute valeur dynamique avant insertion HTML (prevention XSS)."""
    if value is None:
        return fallback
    text = str(value).strip()
    return escape(text) if text else fallback


def format_eur(amount_cents: int | float | None) -> str:
    """Formate un montant en centimes en euros lisibles (ex. 14900 -> '149,00 EUR')."""
    if amount_cents is None:
        return "0,00 EUR"
    euros = float(amount_cents) / 100.0
    return f"{euros:,.2f} EUR".replace(",", " ").replace(".", ",")


def compute_discount_pct(price_cents: int, previous_price_cents: int | None) -> int | None:
    """Retourne le pourcentage de remise lorsque le prix actuel est inferieur a l'ancien prix."""
    if not previous_price_cents or previous_price_cents <= price_cents or previous_price_cents <= 0:
        return None
    return round((1.0 - (price_cents / previous_price_cents)) * 100)


def format_category(category: str | None) -> str:
    """Traduit un code categorie GraphQL en libelle editorial francais."""
    if not category:
        return "Collection"
    return CATEGORY_LABELS.get(category.upper(), category)


def format_order_status(status: str | None) -> str:
    """Traduit un statut de commande en libelle clair pour le client."""
    if not status:
        return "Inconnu"
    return ORDER_STATUS_LABELS.get(status.upper(), status)


def format_iso_date(value: str | None) -> str:
    """Formate un horodatage ISO-8601 en date francaise lisible."""
    if not value:
        return "-"
    # Gere un format de date inattendu sans lever d'exception dans l'interface.
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d/%m/%Y à %H:%M")
    except ValueError:
        return str(value)


def truncate_text(text: str | None, max_length: int = 110) -> str:
    """Tronque proprement une description produit."""
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_length:
        return cleaned
    return f"{cleaned[: max_length - 1].rstrip()}..."
