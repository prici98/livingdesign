"""Tests d'API du service Auth incluant les 4 cas de demonstration RBAC demandes par le jury."""

import pytest
from fastapi.testclient import TestClient
from livingdesign_commons.security import create_access_token, hash_password

from services.auth.app.api.dependencies import get_auth_service
from services.auth.app.core.config import get_auth_settings
from services.auth.app.core.exceptions import AuthServiceError
from services.auth.app.main import create_app
from services.auth.app.models.auth import UserRecord
from services.auth.app.services.auth_service import AuthService


class InMemoryAuthRepository:
    def __init__(self) -> None:
        self._users: dict[int, UserRecord] = {
            1: UserRecord(
                id=1,
                email="admin@livingdesign.example",
                password_hash=hash_password("AdminPass123!"),
                is_active=True,
                roles=["admin"],
            ),
            2: UserRecord(
                id=2,
                email="lea.analyst@livingdesign.example",
                password_hash=hash_password("AnalystPass123!"),
                is_active=True,
                roles=["analyst"],
            ),
            3: UserRecord(
                id=3,
                email="client@livingdesign.example",
                password_hash=hash_password("CustomerPass123!"),
                is_active=True,
                roles=["customer"],
                customer_id=1,
            ),
        }
        self._next_id = 4

    def get_user_by_email(self, email: str) -> UserRecord | None:
        return next((u for u in self._users.values() if u.email == email), None)

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        return self._users.get(user_id)

    def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        roles: list[str],
        customer_id: int | None = None,
    ) -> UserRecord:
        if self.get_user_by_email(email) is not None:
            raise AuthServiceError(409, "https://livingdesign.internal/errors/user-exists", "Doublon", "Existe deja.")
        record = UserRecord(
            id=self._next_id,
            email=email,
            password_hash=password_hash,
            is_active=True,
            roles=list(roles),
            customer_id=customer_id,
        )
        self._users[record.id] = record
        self._next_id += 1
        return record

    def assign_role(self, *, user_id: int, role_name: str) -> UserRecord:
        user = self._users.get(user_id)
        if user is None:
            raise AuthServiceError(404, "https://livingdesign.internal/errors/user-not-found", "Introuvable", "Absent")
        new_roles = sorted(set([*user.roles, role_name]))
        updated = UserRecord(
            id=user.id,
            email=user.email,
            password_hash=user.password_hash,
            is_active=user.is_active,
            roles=new_roles,
            customer_id=user.customer_id,
        )
        self._users[user_id] = updated
        return updated


@pytest.fixture
def client() -> TestClient:
    settings = get_auth_settings()
    repo = InMemoryAuthRepository()
    service = AuthService(repository=repo, jwt_secret=settings.jwt_secret.get_secret_value())
    app = create_app()
    app.dependency_overrides[get_auth_service] = lambda: service
    return TestClient(app)


def test_login_and_refresh_flow(client: TestClient) -> None:
    login_res = client.post(
        "/v1/auth/login",
        json={"email": "admin@livingdesign.example", "password": "AdminPass123!"},
    )
    assert login_res.status_code == 200
    tokens = login_res.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900

    # Refresh token valide -> nouveau jeton d'acces
    refresh_res = client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refresh_res.status_code == 200
    assert "access_token" in refresh_res.json()

    # Mauvais mot de passe -> 401
    bad_login = client.post(
        "/v1/auth/login",
        json={"email": "admin@livingdesign.example", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401


def test_jury_demo_401_missing_401_expired_403_wrong_role_201_right_role(client: TestClient) -> None:
    secret = get_auth_settings().jwt_secret.get_secret_value()
    new_user_payload = {
        "email": "paul.logistics@livingdesign.example",
        "password": "LogisticsPass123!",
        "roles": ["logistics"],
    }

    # Cas 1 : sans jeton -> 401
    no_token = client.post("/v1/admin/users", json=new_user_payload)
    assert no_token.status_code == 401
    assert no_token.headers["content-type"].startswith("application/problem+json")

    # Cas 2 : jeton expire -> 401
    expired_token = create_access_token(subject="1", roles=["admin"], secret=secret, expires_minutes=-5)
    expired_res = client.post(
        "/v1/admin/users",
        json=new_user_payload,
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_res.status_code == 401

    # Cas 3 : mauvais role (analyst) -> 403
    analyst_login = client.post(
        "/v1/auth/login",
        json={"email": "lea.analyst@livingdesign.example", "password": "AnalystPass123!"},
    )
    analyst_token = analyst_login.json()["access_token"]
    forbidden = client.post(
        "/v1/admin/users",
        json=new_user_payload,
        headers={"Authorization": f"Bearer {analyst_token}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.headers["content-type"].startswith("application/problem+json")

    # Cas 4 : bon role (admin) -> 201 Created
    admin_login = client.post(
        "/v1/auth/login",
        json={"email": "admin@livingdesign.example", "password": "AdminPass123!"},
    )
    admin_token = admin_login.json()["access_token"]
    created = client.post(
        "/v1/admin/users",
        json=new_user_payload,
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert created.status_code == 201
    assert created.json()["email"] == "paul.logistics@livingdesign.example"
    assert created.json()["roles"] == ["logistics"]


def test_verify_endpoint_validates_jwt_and_api_key_for_gateway(client: TestClient) -> None:
    secret = get_auth_settings().jwt_secret.get_secret_value()
    api_key = get_auth_settings().service_api_key.get_secret_value()

    # 1. Sans jeton -> 401
    assert client.get("/v1/auth/verify").status_code == 401

    # 2. Jeton expire -> 401
    expired = create_access_token(subject="3", roles=["customer"], secret=secret, expires_minutes=-1, customer_id=1)
    assert client.get("/v1/auth/verify", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # 3. Client customer connecte -> 200 avec customer_id dans le JWT et en-tetes X-Auth-*
    login_res = client.post(
        "/v1/auth/login",
        json={"email": "client@livingdesign.example", "password": "CustomerPass123!"},
    )
    assert login_res.status_code == 200
    customer_token = login_res.json()["access_token"]
    verify_ok = client.get(
        "/v1/auth/verify",
        headers={
            "Authorization": f"Bearer {customer_token}",
            "X-Original-Method": "POST",
            "X-Original-URI": "/api/v1/orders",
        },
    )
    assert verify_ok.status_code == 200
    assert verify_ok.json() == {"sub": "3", "roles": ["customer"], "customer_id": 1}
    assert verify_ok.headers["x-auth-sub"] == "3"
    assert verify_ok.headers["x-auth-roles"] == "customer"
    assert verify_ok.headers["x-auth-customer-id"] == "1"

    # 4. Cle X-API-Key service_account -> 200
    svc_ok = client.get("/v1/auth/verify", headers={"X-API-Key": api_key})
    assert svc_ok.status_code == 200
    assert svc_ok.json()["roles"] == ["service_account"]


def test_admin_creating_customer_user_requires_customer_id(client: TestClient) -> None:
    admin_token = client.post(
        "/v1/auth/login",
        json={"email": "admin@livingdesign.example", "password": "AdminPass123!"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {admin_token}"}

    missing_cid = client.post(
        "/v1/admin/users",
        json={"email": "nouveau.client@livingdesign.example", "password": "ClientPass123!", "roles": ["customer"]},
        headers=headers,
    )
    assert missing_cid.status_code == 422

    ok = client.post(
        "/v1/admin/users",
        json={
            "email": "nouveau.client@livingdesign.example",
            "password": "ClientPass123!",
            "roles": ["customer"],
            "customer_id": 99,
        },
        headers=headers,
    )
    assert ok.status_code == 201
    assert ok.json()["customer_id"] == 99
    assert ok.json()["roles"] == ["customer"]
