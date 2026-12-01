"""Regles metier pures du service Catalog et correspondance des categories GraphQL <-> Pydantic."""

from livingdesign_commons.models.product import Category

# Correspondance explicite entre les identifiants GraphQL (sans espaces/accents) et l'enum Python Category.
GRAPHQL_TO_DOMAIN_CATEGORY: dict[str, Category] = {
    "LUMINAIRES": Category.LUMINAIRES,
    "CANAPES_FAUTEUILS": Category.CANAPES,
    "LITS_LITERIE": Category.LITS,
    "DECORATION": Category.DECORATION,
    "TEXTILES": Category.TEXTILES,
    "RANGEMENT": Category.RANGEMENT,
    "CUISINE_ARTS_TABLE": Category.CUISINE,
    "TABLES_CHAISES": Category.TABLES,
    "AUTRES": Category.AUTRES,
}

DOMAIN_TO_GRAPHQL_CATEGORY: dict[Category, str] = {
    domain_cat: gql_name for gql_name, domain_cat in GRAPHQL_TO_DOMAIN_CATEGORY.items()
}

MAX_PAGE_LIMIT = 100


def to_domain_category(graphql_category_name: str) -> Category:
    """Convertit un nom de categorie GraphQL en enum Category de livingdesign_commons."""
    if graphql_category_name not in GRAPHQL_TO_DOMAIN_CATEGORY:
        raise ValueError(f"Categorie GraphQL inconnue : {graphql_category_name}")
    return GRAPHQL_TO_DOMAIN_CATEGORY[graphql_category_name]


def to_graphql_category_name(category: Category) -> str:
    """Convertit un enum Category de livingdesign_commons en identifiant GraphQL."""
    return DOMAIN_TO_GRAPHQL_CATEGORY[category]


def validate_price_update(new_price_cents: int, current_price_cents: int) -> tuple[int, int | None]:
    """Valide une mise a jour de prix en respectant la regle previous_price_cents > price_cents.

    Si le nouveau prix est inferieur au prix courant, l'ancien prix est conserve comme
    previous_price_cents (prix barre). Sinon, previous_price_cents est reinitialise a None.
    """
    if new_price_cents <= 0:
        raise ValueError("price_cents doit etre strictement positif")

    if new_price_cents < current_price_cents:
        return new_price_cents, current_price_cents
    return new_price_cents, None


def validate_pagination(limit: int, offset: int) -> tuple[int, int]:
    """Valide les bornes de pagination par offset."""
    if limit < 1 or limit > MAX_PAGE_LIMIT:
        raise ValueError(f"limit doit etre compris entre 1 et {MAX_PAGE_LIMIT}")
    if offset < 0:
        raise ValueError("offset doit etre >= 0")
    return limit, offset
