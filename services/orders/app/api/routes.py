"""Routes HTTP REST du microservice Orders, conformes a contracts/openapi/orders.yaml."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from livingdesign_commons.security import AuthPrincipal, require_role

from ..core.config import get_orders_settings
from ..models.order import OrderStatus
from ..schemas.order import HealthResponse, OrderCreateRequest, OrderResponse
from ..services.order_saga_service import OrderSagaService, RequestedOrderItem
from .dependencies import get_order_saga_service

logger = logging.getLogger(__name__)
router = APIRouter()

_jwt_secret = lambda: get_orders_settings().jwt_secret.get_secret_value()  # noqa: E731
_svc_key = lambda: get_orders_settings().service_api_key.get_secret_value()  # noqa: E731

_GLOBAL_ORDER_ROLES = {"admin", "analyst", "logistics", "service_account"}

require_order_writer = require_role(
    "admin",
    "service_account",
    "customer",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_order_reader = require_role(
    "admin",
    "analyst",
    "logistics",
    "service_account",
    "customer",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)


def _resolve_customer_scope(principal: AuthPrincipal, *, action: str) -> int | None:
    """Retourne le customer_id impose si le principal est uniquement client, ou None pour les roles internes."""
    if set(principal.roles) & _GLOBAL_ORDER_ROLES:
        return None
    if principal.customer_id is None:
        logger.warning(
            "AUTH_REFUSED status=403 user=%s roles=%s action=%s reason=missing_customer_id",
            principal.sub,
            list(principal.roles),
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Aucun identifiant client associe a ce compte.",
        )
    return principal.customer_id


@router.post(
    "/v1/orders",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Creer une commande (Orchestration Saga)",
)
def create_order(
    payload: OrderCreateRequest,
    response: Response,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    service: Annotated[OrderSagaService, Depends(get_order_saga_service)],
    principal: Annotated[AuthPrincipal, Depends(require_order_writer)],
) -> OrderResponse:
    """Orchestre une commande de maniere idempotente (201 si creee, 200 si rejouee)."""
    scoped_customer_id = _resolve_customer_scope(principal, action="POST /v1/orders")
    if scoped_customer_id is not None and payload.customer_id != scoped_customer_id:
        logger.warning(
            "AUTH_REFUSED status=403 user=%s roles=%s action=POST /v1/orders target_customer=%s own_customer=%s",
            principal.sub,
            list(principal.roles),
            payload.customer_id,
            scoped_customer_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Un client ne peut creer une commande que pour son propre compte.",
        )

    requested_items = [
        RequestedOrderItem(
            product_id=item.product_id,
            quantity=item.quantity,
            warehouse_id=item.warehouse_id,
        )
        for item in payload.items
    ]
    record, created = service.create_order(
        idempotency_key=idempotency_key,
        customer_id=scoped_customer_id if scoped_customer_id is not None else payload.customer_id,
        requested_items=requested_items,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return OrderResponse.from_record(record)


@router.get(
    "/v1/orders",
    response_model=list[OrderResponse],
    summary="Lister les commandes",
)
def list_orders(
    response: Response,
    service: Annotated[OrderSagaService, Depends(get_order_saga_service)],
    principal: Annotated[AuthPrincipal, Depends(require_order_reader)],
    customer_id: Annotated[int | None, Query(ge=1)] = None,
    order_status: Annotated[OrderStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[OrderResponse]:
    """Retourne les commandes recentes filtrees et paginees (scope client strict pour customer)."""
    scoped_customer_id = _resolve_customer_scope(principal, action="GET /v1/orders")
    if scoped_customer_id is not None:
        if customer_id is not None and customer_id != scoped_customer_id:
            logger.warning(
                "AUTH_REFUSED status=403 user=%s roles=%s action=GET /v1/orders target_customer=%s own_customer=%s",
                principal.sub,
                list(principal.roles),
                customer_id,
                scoped_customer_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acces interdit aux commandes d'un autre client.",
            )
        effective_customer_id: int | None = scoped_customer_id
    else:
        effective_customer_id = customer_id

    summary = service.summarize_orders(customer_id=effective_customer_id, status=order_status)
    response.headers["X-Total-Count"] = str(summary.total_count)
    response.headers["X-Paid-Count"] = str(summary.paid_count)
    response.headers["X-Failed-Count"] = str(summary.failed_count)
    response.headers["X-Paid-Revenue-Cents"] = str(summary.paid_revenue_cents)
    records = service.list_orders(
        customer_id=effective_customer_id,
        status=order_status,
        limit=limit,
        offset=offset,
    )
    return [OrderResponse.from_record(record) for record in records]


@router.get(
    "/v1/orders/{order_id}",
    response_model=OrderResponse,
    summary="Consulter une commande par identifiant",
)
def get_order_by_id(
    order_id: Annotated[int, Path(ge=1)],
    service: Annotated[OrderSagaService, Depends(get_order_saga_service)],
    principal: Annotated[AuthPrincipal, Depends(require_order_reader)],
) -> OrderResponse:
    """Retourne le detail d'une commande et ses lignes (un client ne peut lire que ses commandes)."""
    scoped_customer_id = _resolve_customer_scope(principal, action=f"GET /v1/orders/{order_id}")
    record = service.get_order(order_id)
    if scoped_customer_id is not None and record.customer_id != scoped_customer_id:
        logger.warning(
            "AUTH_REFUSED status=403 user=%s roles=%s action=GET /v1/orders/%s owner_customer=%s own_customer=%s",
            principal.sub,
            list(principal.roles),
            order_id,
            record.customer_id,
            scoped_customer_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acces interdit a la commande d'un autre client.",
        )
    return OrderResponse.from_record(record)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Verification de disponibilite",
)
def health_check() -> HealthResponse:
    """Sonde publique utilisee par Docker et l'API Gateway."""
    return HealthResponse(status="healthy")
