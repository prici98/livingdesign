"""Routes HTTP du service tableau de bord."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from livingdesign_commons.security import AuthPrincipal

from ..schemas.dashboard import Alert, DashboardSummary
from ..services.dashboard_service import DashboardService
from .dependencies import get_dashboard_service, require_dashboard_reader

router = APIRouter()

# Annotated : la dépendance est déclarée une fois et réutilisée par les deux routes.
Reader = Annotated[AuthPrincipal, Depends(require_dashboard_reader)]       # 401 sans jeton, 403 sans le bon rôle
Service = Annotated[DashboardService, Depends(get_dashboard_service)]


@router.get("/v1/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(
    request: Request,
    principal: Reader,
    service: Service,
    alerts_limit: int = Query(10, ge=1, le=100, description="Nombre d'alertes renvoyées"),
) -> DashboardSummary:
    """Synthese temps reel et remplissage des entrepots, filtres selon le role connecte."""
    result = service.summary(alerts_limit, roles=principal.roles)
    gauge = getattr(request.app.state, "warehouse_fill_gauge", None)
    if gauge is not None:
        for wh in result.warehouses:
            gauge.labels(warehouse=wh.warehouse, city=wh.city or "").set(wh.fill_pct)
    return result


@router.get("/v1/dashboard/alerts", response_model=list[Alert], tags=["dashboard"])
def dashboard_alerts(
    principal: Reader,
    service: Service,
    limit: int = Query(50, ge=1, le=500),
    alert_type: Literal["LOW_STOCK", "ORDER_SPIKE"] | None = Query(None, description="Filtrer par type"),
) -> list[Alert]:
    """Les dernières alertes (filtrées selon le périmètre métier du rôle connecté)."""
    return service.alerts(limit, alert_type, roles=principal.roles)


@router.get("/health", tags=["supervision"])
def health() -> dict[str, str]:
    return {"status": "ok"}
