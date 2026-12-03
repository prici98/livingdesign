"""Routes HTTP REST du microservice Orders, conformes a contracts/openapi/orders.yaml."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Response, status
from livingdesign_commons.security import AuthPrincipal, require_role

from ..core.config import get_orders_settings
from ..models.order import OrderStatus
from ..schemas.order import HealthResponse, OrderCreateRequest, OrderResponse
from ..services.order_saga_service import OrderSagaService, RequestedOrderItem
from .dependencies import get_order_saga_service

router = APIRouter()

_jwt_secret = lambda: get_orders_settings().jwt_secret.get_secret_value()  # noqa: E731
_svc_key = lambda: get_orders_settings().service_api_key.get_secret_value()  # noqa: E731

require_order_writer = require_role(
    "admin",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_order_reader = require_role(
    "admin",
    "analyst",
    "logistics",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)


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
    _principal: Annotated[AuthPrincipal, Depends(require_order_writer)],
) -> OrderResponse:
    """Orchestre une commande de maniere idempotente (201 si creee, 200 si rejouee)."""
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
        customer_id=payload.customer_id,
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
    service: Annotated[OrderSagaService, Depends(get_order_saga_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_order_reader)],
    customer_id: Annotated[int | None, Query(ge=1)] = None,
    order_status: Annotated[OrderStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[OrderResponse]:
    """Retourne les commandes recentes filtrees et paginees."""
    records = service.list_orders(
        customer_id=customer_id,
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
    _principal: Annotated[AuthPrincipal, Depends(require_order_reader)],
) -> OrderResponse:
    """Retourne le detail d'une commande et ses lignes."""
    record = service.get_order(order_id)
    return OrderResponse.from_record(record)


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Verification de disponibilite",
)
def health_check() -> HealthResponse:
    """Sonde publique utilisee par Docker et l'API Gateway."""
    return HealthResponse(status="healthy")
