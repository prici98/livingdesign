"""Routes HTTP REST du microservice Inventory, conformes a contracts/openapi/inventory.yaml."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status
from livingdesign_commons.security import AuthPrincipal, require_role

from ..core.config import get_inventory_settings
from ..schemas.inventory import (
    HealthResponse,
    LowStockAlertResponse,
    ProductStockSummaryResponse,
    ReservationCreateRequest,
    ReservationResponse,
    StockCreateRequest,
    StockUpdateRequest,
    WarehouseFillRateResponse,
    WarehouseResponse,
    WarehouseStockItemResponse,
)
from ..services.inventory_service import InventoryService
from .dependencies import get_inventory_service

router = APIRouter()

_jwt_secret = lambda: get_inventory_settings().jwt_secret.get_secret_value()  # noqa: E731
_svc_key = lambda: get_inventory_settings().service_api_key.get_secret_value()  # noqa: E731

require_stock_reader = require_role(
    "admin",
    "catalog_manager",
    "analyst",
    "logistics",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_stock_writer = require_role(
    "admin",
    "logistics",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_saga_operator = require_role(
    "admin",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_reservation_reader = require_role(
    "admin",
    "analyst",
    "logistics",
    "service_account",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)
require_warehouse_reader = require_role(
    "admin",
    "analyst",
    "logistics",
    jwt_secret_provider=_jwt_secret,
    service_api_key_provider=_svc_key,
)


@router.post(
    "/v1/stock",
    response_model=WarehouseStockItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initialiser le stock d'un nouveau produit dans un entrepot",
)
def create_stock(
    payload: StockCreateRequest,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_stock_writer)],
) -> WarehouseStockItemResponse:
    """Cree une nouvelle entree de stock produit/entrepot (admin, logistics, service_account)."""
    record = service.create_stock(
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        quantity=payload.quantity,
        low_stock_threshold=payload.low_stock_threshold,
    )
    return WarehouseStockItemResponse.from_record(record)


@router.put(
    "/v1/inventory/{id}",
    response_model=WarehouseStockItemResponse,
    summary="Mettre a jour le niveau de stock d'un produit",
)
def update_inventory(
    id: Annotated[int, Path(ge=1)],
    payload: StockUpdateRequest,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_stock_writer)],
) -> WarehouseStockItemResponse:
    """Ajuste la quantite physique ou le seuil d'alerte d'un produit (admin, logistics, service_account)."""
    record = service.update_stock(
        product_id=id,
        warehouse_id=payload.warehouse_id,
        quantity=payload.quantity,
        low_stock_threshold=payload.low_stock_threshold,
    )
    return WarehouseStockItemResponse.from_record(record)


@router.get(
    "/v1/stock/low-stock",
    response_model=list[LowStockAlertResponse],
    summary="Lister les produits en stock critique",
)
def get_low_stock_alerts(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_stock_reader)],
) -> list[LowStockAlertResponse]:
    """Retourne les produits dont le stock disponible est inferieur ou egal au seuil."""
    alerts = service.get_low_stock_alerts()
    return [LowStockAlertResponse.from_record(alert) for alert in alerts]


@router.get(
    "/v1/stock/{product_id}",
    response_model=ProductStockSummaryResponse,
    summary="Consulter le stock d'un produit",
)
def get_stock_by_product_id(
    product_id: Annotated[int, Path(ge=1)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_stock_reader)],
) -> ProductStockSummaryResponse:
    """Retourne la synthese consolidee du stock d'un produit et son detail par entrepot."""
    items = service.get_product_stock(product_id)
    total_physical = sum(item.quantity for item in items)
    total_reserved = sum(item.reserved for item in items)
    return ProductStockSummaryResponse(
        product_id=product_id,
        total_physical_quantity=total_physical,
        total_reserved=total_reserved,
        total_available=total_physical - total_reserved,
        warehouses=[WarehouseStockItemResponse.from_record(item) for item in items],
    )


@router.post(
    "/v1/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Creer une reservation de stock (Saga)",
)
def create_reservation(
    payload: ReservationCreateRequest,
    response: Response,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_saga_operator)],
) -> ReservationResponse:
    """Reserve une quantite de maniere idempotente (201 si creee, 200 si rejouee)."""
    record, created = service.create_reservation(
        reservation_id=payload.id,
        order_id=payload.order_id,
        product_id=payload.product_id,
        warehouse_id=payload.warehouse_id,
        quantity=payload.quantity,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return ReservationResponse.from_record(record)


@router.get(
    "/v1/reservations/order/{order_id}",
    response_model=list[ReservationResponse],
    summary="Consulter les reservations d'une commande",
)
def get_reservations_by_order_id(
    order_id: Annotated[int, Path(ge=1)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_reservation_reader)],
) -> list[ReservationResponse]:
    """Liste toutes les reservations associees a une commande."""
    records = service.get_reservations_for_order(order_id)
    return [ReservationResponse.from_record(record) for record in records]


@router.get(
    "/v1/reservations/{reservation_id}",
    response_model=ReservationResponse,
    summary="Consulter une reservation par identifiant",
)
def get_reservation_by_id(
    reservation_id: UUID,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_reservation_reader)],
) -> ReservationResponse:
    """Retourne le detail d'une reservation par son UUID."""
    record = service.get_reservation(reservation_id)
    return ReservationResponse.from_record(record)


@router.post(
    "/v1/reservations/{reservation_id}/release",
    response_model=ReservationResponse,
    summary="Liberer une reservation (Compensation Saga)",
)
def release_reservation(
    reservation_id: UUID,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_saga_operator)],
) -> ReservationResponse:
    """Libere le stock reserve lors d'un echec de paiement ou annulation de commande."""
    record = service.release_reservation(reservation_id)
    return ReservationResponse.from_record(record)


@router.post(
    "/v1/reservations/{reservation_id}/commit",
    response_model=ReservationResponse,
    summary="Confirmer une reservation (Validation Saga)",
)
def commit_reservation(
    reservation_id: UUID,
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_saga_operator)],
) -> ReservationResponse:
    """Valide definitivement la sortie de stock apres paiement confirme."""
    record = service.commit_reservation(reservation_id)
    return ReservationResponse.from_record(record)


@router.get(
    "/v1/warehouses/fill-rate",
    response_model=list[WarehouseFillRateResponse],
    summary="Consulter le taux de remplissage des entrepots",
)
def get_warehouses_fill_rate(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_warehouse_reader)],
) -> list[WarehouseFillRateResponse]:
    """Retourne le taux d'occupation de chaque entrepot et son statut saturation."""
    rates = service.get_warehouses_fill_rate()
    return [WarehouseFillRateResponse.from_record(rate) for rate in rates]


@router.get(
    "/v1/warehouses",
    response_model=list[WarehouseResponse],
    summary="Lister les entrepots logistiques",
)
def get_warehouses(
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_warehouse_reader)],
) -> list[WarehouseResponse]:
    """Retourne la liste des entrepots."""
    warehouses = service.get_warehouses()
    return [WarehouseResponse.from_record(warehouse) for warehouse in warehouses]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Verification de disponibilite",
)
def health_check() -> HealthResponse:
    """Sonde publique utilisee par Docker et l'API Gateway."""
    return HealthResponse(status="healthy")
