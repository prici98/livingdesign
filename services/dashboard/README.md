# dashboard — port 8006 — Python / FastAPI

Alimente les onglets **Vue d'ensemble** et **Logistique** de l'écran. Lit uniquement le schéma `analytics`
(rôle `analytics_svc`), rempli par le job Spark Streaming et par le pipeline du lakehouse.

| Route | Rôles autorisés | Contenu |
|---|---|---|
| `GET /v1/dashboard/summary` | admin, catalog_manager, analyst, logistics | Chiffres du jour, commandes par minute sur 1 h, alertes, délai de détection, remplissage des entrepôts, catégories les plus vues |
| `GET /v1/dashboard/alerts?alert_type=LOW_STOCK` | les mêmes | Dernières alertes, filtrables |
| `GET /health`, `GET /metrics` | public (réseau interne) | Santé et métriques Prometheus |

Contrôle des rôles : `require_role` de `libs/livingdesign_commons/security.py` (matrice : `docs/rbac-matrix.md`).
Sans jeton → 401 ; compte technique → 403.

Documentation interactive : http://localhost:8006/docs — Tests : `uv run pytest services/dashboard`.
