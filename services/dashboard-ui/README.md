# services/dashboard-ui/ — Tableau de bord LivingDesign (5 onglets)

Application Streamlit modulaire consommant **exclusivement** l'API Gateway NGINX (`GATEWAY_URL`, port `8080`) avec authentification JWT (`Authorization: Bearer <token>`).

## Architecture modulaire

- `app/config.py` : lecture de `GATEWAY_URL` et `GRAFANA_URL`.
- `app/api_client.py` : client HTTP/GraphQL unique avec gestion RFC 9457 (`401`, `403`, `409`, `503`) et mesure de latence.
- `app/theme.py` : identite visuelle scandinave LivingDesign et badges d'etat.
- `app/components/` :
  - `auth_sidebar.py` : connexion JWT, affichage des roles et mode jeton manuel pour la demo jury.
  - `tab_overview.py` : Onglet 1 — Vue d'ensemble temps reel (`GET /api/v1/dashboard/summary`).
  - `tab_orders.py` : Onglet 2 — Commandes, filtres et creation Saga avec `Idempotency-Key`.
  - `tab_catalog.py` : Onglet 3 — Catalogue GraphQL, attributs dynamiques et mutation de prix.
  - `tab_logistics.py` : Onglet 4 — Occupation des entrepots et alertes de rupture de stock.
  - `tab_observability.py` : Onglet 5 — Sondes de sante en direct et integration Grafana.

## Demarrage local

```bash
GATEWAY_URL=http://localhost:8080 streamlit run services/dashboard-ui/streamlit_app.py
```
