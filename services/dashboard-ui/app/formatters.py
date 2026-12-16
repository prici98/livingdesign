"""Fonctions pures de formatage metier et d'echappement HTML (XSS-safe)."""

from datetime import datetime
from html import escape

CATEGORY_LABELS: dict[str, str] = {
    "ALL": "Toutes les catégories",
    "LUMINAIRES": "Luminaires",
    "CANAPES_FAUTEUILS": "Canapés & Fauteuils",
    "LITS_LITERIE": "Lits & Literie",
    "DECORATION": "Décoration",
    "TEXTILES": "Textiles",
    "RANGEMENT": "Rangement",
    "CUISINE_ARTS_TABLE": "Cuisine & Arts de la table",
    "TABLES_CHAISES": "Tables & Chaises",
    "AUTRES": "Autres",
}

ORDER_STATUS_LABELS: dict[str, str] = {
    "ALL": "Tous les statuts",
    "PAID": "Payée",
    "PENDING": "En attente",
    "PREPARING": "En préparation",
    "SHIPPED": "Expédiée",
    "DELIVERED": "Livrée",
    "PAYMENT_FAILED": "Paiement refusé",
    "CANCELLED": "Annulée",
}

PRODUCT_STATUS_LABELS: dict[str, str] = {
    "ALL": "Tous les statuts",
    "ACTIVE": "Actif",
    "INACTIVE": "Inactif",
}

ALERT_TYPE_LABELS: dict[str, str] = {
    "LOW_STOCK": "Stock faible",
    "OUT_OF_STOCK": "Rupture de stock",
    "ORDER_SPIKE": "Pic de commandes",
    "PAYMENT_FAILURE_SPIKE": "Pic de paiements refusés",
    "WAREHOUSE_SATURATION": "Saturation d'entrepôt",
}

SEVERITY_LABELS: dict[str, str] = {
    "INFO": "Information",
    "WARNING": "Attention",
    "CRITICAL": "Critique",
}

WAREHOUSE_STATUS_LABELS: dict[str, str] = {
    "NORMAL": "Normal",
    "SATURATION_PROCHE": "Saturation proche",
    "CRITICAL": "Saturé",
}


def safe_text(value: object, fallback: str = "-") -> str:
    """Echappe toute valeur dynamique avant insertion HTML pour prevenir les failles XSS."""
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
    """Calcule le pourcentage de remise si l'ancien prix est superieur au prix actuel."""
    if not previous_price_cents or previous_price_cents <= price_cents or previous_price_cents <= 0:
        return None
    return round((1.0 - (price_cents / previous_price_cents)) * 100)


def format_iso_datetime(value: str | None, *, short: bool = False) -> str:
    """Convertit un horodatage ISO-8601 en date francaise lisible sans planter sur format inconnu."""
    if not value:
        return "-"
    # Gere les chaines non-ISO ou malformees en retournant la valeur brute echappee.
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%H:%M") if short else dt.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(value)


def format_category_label(category: str | None) -> str:
    """Traduit un code categorie GraphQL en libelle francais lisible."""
    if not category:
        return "Non classé"
    return CATEGORY_LABELS.get(category.upper(), category)


def format_order_status_label(status: str | None) -> str:
    """Traduit un statut de commande en libelle francais lisible."""
    if not status:
        return "Inconnu"
    return ORDER_STATUS_LABELS.get(status.upper(), status)


def format_alert_type_label(alert_type: str | None) -> str:
    """Traduit un type d'alerte technique en libelle metier clair."""
    if not alert_type:
        return "Alerte"
    return ALERT_TYPE_LABELS.get(alert_type.upper(), alert_type.replace("_", " ").capitalize())


def format_severity_label(severity: str | None) -> str:
    """Traduit un niveau de severite en libelle francais."""
    if not severity:
        return "Attention"
    return SEVERITY_LABELS.get(severity.upper(), severity)


def format_warehouse_status_label(status: str | None) -> str:
    """Traduit un statut d'entrepot en libelle francais."""
    if not status:
        return "Normal"
    return WAREHOUSE_STATUS_LABELS.get(status.upper(), status.replace("_", " ").capitalize())


def truncate_text(text: str | None, max_length: int = 120) -> str:
    """Tronque proprement une description longue avec ellipse typographique."""
    if not text:
        return ""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_length:
        return cleaned
    return f"{cleaned[: max_length - 1].rstrip()}..."
