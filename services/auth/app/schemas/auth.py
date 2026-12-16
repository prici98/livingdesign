"""Schemas Pydantic conformes a contracts/openapi/auth.yaml."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

RoleName = Literal[
    "admin",
    "catalog_manager",
    "logistics",
    "analyst",
    "service_account",
    "customer",
]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3)
    password: str = Field(min_length=8)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str = Field(min_length=10)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 900


class UserCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3)
    password: str = Field(min_length=8)
    roles: list[RoleName] = Field(min_length=1)
    customer_id: PositiveInt | None = None


class RoleAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: PositiveInt
    role: RoleName


class UserResponse(BaseModel):
    id: int
    email: str
    is_active: bool
    roles: list[str]
    customer_id: int | None = None


class HealthResponse(BaseModel):
    status: str = "healthy"
