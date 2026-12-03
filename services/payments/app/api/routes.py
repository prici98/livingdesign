"""Routes HTTP REST du microservice Payments, conformes a contracts/openapi/payments.yaml."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Response, status
from livingdesign_commons.security import AuthPrincipal, require_role

from ..core.config import get_payments_settings
from ..schemas.payment import HealthResponse, PaymentCreateRequest, PaymentResponse
from ..services.payment_service import PaymentService
from .dependencies import get_payment_service

router = APIRouter()

_jwt_secret = lambda: get_payments_settings().jwt_secret.get_secret_value()  # noqa: E731
_svc_key = lambda: get_payments_settings().service_api_key.get_secret_value()  # noqa: E731

require_payment_writer = require_role(
    "admin",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_payment_reader = require_role(
    "admin",
    "analyst",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)


@router.post(
    "/v1/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Executer un paiement",
)
def process_payment(
    payload: PaymentCreateRequest,
    response: Response,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
    service: Annotated[PaymentService, Depends(get_payment_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_payment_writer)],
) -> PaymentResponse:
    """Traite un paiement idempotent (201 si cree, 200 si rejoue avec la meme cle)."""
    record, created = service.process_payment(
        order_id=payload.order_id,
        amount_cents=payload.amount_cents,
        idempotency_key=idempotency_key,
        body_idempotency_key=payload.idempotency_key,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return PaymentResponse.from_record(record)


@router.get(
    "/v1/payments/{payment_id}",
    response_model=PaymentResponse,
    summary="Consulter un paiement par identifiant",
)
def get_payment_by_id(
    payment_id: Annotated[int, Path(ge=1)],
    service: Annotated[PaymentService, Depends(get_payment_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_payment_reader)],
) -> PaymentResponse:
    """Retourne le detail d'un paiement existant."""
    record = service.get_payment(payment_id)
    return PaymentResponse.from_record(record)


@router.get(
    "/v1/payments/order/{order_id}",
    response_model=list[PaymentResponse],
    summary="Consulter les paiements d'une commande",
)
def get_payments_by_order_id(
    order_id: Annotated[int, Path(ge=1)],
    service: Annotated[PaymentService, Depends(get_payment_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_payment_reader)],
) -> list[PaymentResponse]:
    """Retourne les paiements associes a une commande."""
    records = service.get_payments_for_order(order_id)
    return [PaymentResponse.from_record(record) for record in records]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Verification de disponibilite",
)
def health_check() -> HealthResponse:
    """Sonde publique utilisee par Docker et l'API Gateway."""
    return HealthResponse(status="healthy")
