"""Tests unitaires purs des regles metier et du mapping de categories du service Catalog."""

import pytest
from livingdesign_commons.models.product import Category

from services.catalog.app.domain.rules import (
    GRAPHQL_TO_DOMAIN_CATEGORY,
    to_domain_category,
    to_graphql_category_name,
    validate_pagination,
    validate_price_update,
)


def test_category_mapping_covers_every_common_category() -> None:
    """Garantit une bijection complete entre Category (Pydantic) et Category (GraphQL)."""
    assert len(GRAPHQL_TO_DOMAIN_CATEGORY) == len(Category)
    for domain_cat in Category:
        gql_name = to_graphql_category_name(domain_cat)
        assert to_domain_category(gql_name) == domain_cat


def test_unknown_graphql_category_raises() -> None:
    with pytest.raises(ValueError, match="inconnue"):
        to_domain_category("INEXISTANTE")


def test_price_update_discount_and_increase() -> None:
    # Baisse de prix : l'ancien prix devient previous_price_cents
    assert validate_price_update(new_price_cents=49_900, current_price_cents=59_900) == (49_900, 59_900)
    # Hausse de prix : previous_price_cents est reinitialise a None
    assert validate_price_update(new_price_cents=65_000, current_price_cents=59_900) == (65_000, None)


def test_price_update_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        validate_price_update(new_price_cents=0, current_price_cents=5_000)


def test_pagination_bounds() -> None:
    assert validate_pagination(20, 0) == (20, 0)
    with pytest.raises(ValueError):
        validate_pagination(0, 0)
    with pytest.raises(ValueError):
        validate_pagination(101, 0)
    with pytest.raises(ValueError):
        validate_pagination(10, -1)
