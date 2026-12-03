"""Dépendances FastAPI : fabriquées ici, remplaçables dans les tests (dependency_overrides)."""

from functools import lru_cache

from livingdesign_commons.security import require_role

from ..core.config import get_dashboard_settings
from ..repositories.analytics_repository import AnalyticsRepository
from ..services.dashboard_service import DashboardService

# Matrice des droits (docs/rbac-matrix.md) : GET /v1/dashboard/summary est lisible par
# admin, catalog_manager, analyst et logistics ; pas par les comptes techniques.
DASHBOARD_READERS = ("admin", "catalog_manager", "analyst", "logistics")
require_dashboard_reader = require_role(*DASHBOARD_READERS)


@lru_cache
def get_dashboard_service() -> DashboardService:
    return DashboardService(AnalyticsRepository(get_dashboard_settings().database_dsn))
