"""Routes HTTP du service tableau de bord."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from livingdesign_commons.security import AuthPrincipal
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from ..schemas.dashboard import Alert, DashboardSummary
from ..services.dashboard_service import DashboardService
from .dependencies import get_dashboard_service, require_dashboard_reader

router = APIRouter()

# Annotated : la dépendance est déclarée une fois et réutilisée par les deux routes.
Reader = Annotated[AuthPrincipal, Depends(require_dashboard_reader)]       # 401 sans jeton, 403 sans le bon rôle
Service = Annotated[DashboardService, Depends(get_dashboard_service)]


@router.get("/v1/dashboard/summary", response_model=DashboardSummary, tags=["dashboard"])
def dashboard_summary(
    _: Reader,
    service: Service,
    alerts_limit: int = Query(10, ge=1, le=100, description="Nombre d'alertes renvoyées"),
) -> DashboardSummary:
    """Chiffres du jour, courbe de la dernière heure, alertes temps réel et remplissage des entrepôts."""
    return service.summary(alerts_limit)


@router.get("/v1/dashboard/alerts", response_model=list[Alert], tags=["dashboard"])
def dashboard_alerts(
    _: Reader,
    service: Service,
    limit: int = Query(50, ge=1, le=500),
    alert_type: Literal["LOW_STOCK", "ORDER_SPIKE"] | None = Query(None, description="Filtrer par type"),
) -> list[Alert]:
    """Les dernières alertes (onglet Logistique : alert_type=LOW_STOCK)."""
    return service.alerts(limit, alert_type)


@router.get("/health", tags=["supervision"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Métriques au format Prometheus (requêtes, temps de réponse)."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
