"""Tests unitaires de la securite partagee : bcrypt, JWT (valide/expire) et RBAC require_role."""

import pytest

from livingdesign_commons.security import (
    AuthError,
    authenticate_request,
    authorize_roles,
    create_access_token,
    decode_token,
    hash_password,
    verify_password,
)

TEST_SECRET = "super-secret-jwt-key-for-unit-tests-32-bytes"


def test_bcrypt_password_hashing_and_verification() -> None:
    hashed = hash_password("LivingDesign2026!")
    assert hashed != "LivingDesign2026!"
    assert verify_password("LivingDesign2026!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_create_and_decode_valid_token() -> None:
    token = create_access_token(subject="user-42", roles=["analyst"], secret=TEST_SECRET, expires_minutes=15)
    principal = decode_token(token, secret=TEST_SECRET)
    assert principal.sub == "user-42"
    assert principal.roles == ("analyst",)


def test_jwt_expired_token_raises_401() -> None:
    expired = create_access_token(subject="user-42", roles=["admin"], secret=TEST_SECRET, expires_minutes=-1)
    with pytest.raises(AuthError) as exc_info:
        authenticate_request(
            authorization=f"Bearer {expired}",
            api_key=None,
            jwt_secret=TEST_SECRET,
            action="POST /v1/orders",
        )
    assert exc_info.value.status_code == 401


def test_missing_token_raises_401() -> None:
    with pytest.raises(AuthError) as exc_info:
        authenticate_request(
            authorization=None,
            api_key=None,
            jwt_secret=TEST_SECRET,
            action="POST /v1/orders",
        )
    assert exc_info.value.status_code == 401


def test_rbac_wrong_role_raises_403_and_right_role_passes() -> None:
    token = create_access_token(subject="lea-analyst", roles=["analyst"], secret=TEST_SECRET)
    principal = authenticate_request(authorization=f"Bearer {token}", api_key=None, jwt_secret=TEST_SECRET)

    # Un analyst n'a pas le droit d'appeler POST /v1/orders (403)
    with pytest.raises(AuthError) as exc_info:
        authorize_roles(principal, ("admin", "service_account"), action="POST /v1/orders")
    assert exc_info.value.status_code == 403

    # Un analyst a le droit de lire GET /v1/orders
    assert authorize_roles(principal, ("admin", "analyst", "logistics"), action="GET /v1/orders") == principal


def test_service_account_api_key_authentication() -> None:
    principal = authenticate_request(
        authorization=None,
        api_key="svc-secret-key",
        jwt_secret=TEST_SECRET,
        service_api_key="svc-secret-key",
        action="POST /v1/reservations",
    )
    assert principal.sub == "service_account"
    assert "service_account" in principal.roles
    assert principal.customer_id is None


def test_jwt_customer_id_claim_roundtrip_without_pii() -> None:
    token = create_access_token(
        subject="user-99",
        roles=["customer"],
        secret=TEST_SECRET,
        customer_id=42,
    )
    principal = decode_token(token, secret=TEST_SECRET)
    assert principal.sub == "user-99"
    assert principal.roles == ("customer",)
    assert principal.customer_id == 42
