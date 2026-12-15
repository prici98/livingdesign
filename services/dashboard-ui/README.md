# services/dashboard-ui/ — Tableau de bord LivingDesign (6 vues metier)

Application Streamlit modulaire consommant **exclusivement** l'API Gateway NGINX (`GATEWAY_URL`, port `8080`) avec authentification JWT (`Authorization: Bearer <token>`).

## Architecture modulaire

- `app/config.py` : lecture de `GATEWAY_URL`, `GATEWAY_PUBLIC_URL`, `GRAFANA_URL`, `PROMETHEUS_URL`, `GEMINI_API_KEY` et `GEMINI_MODEL`.
- `app/api_client.py` : client HTTP/GraphQL unique avec gestion RFC 9457 (`401`, `403`, `409`, `429`, `503`), renouvellement de session et mesure de latence.
- `app/ai_assistant.py` & `app/chat_store.py` : Assistant Analytique IA (`gemini-3.1-flash-lite` + repli local deterministe), grounding RBAC temps reel, gestion multi-conversations et pagination.
- `app/auth_utils.py` : inspection pure des claims JWT (`sub`, `roles`, `exp`) et calcul de duree de validite restante.
- `app/formatters.py` : fonctions pures de formatage (EUR, remises, horodatages ISO, libelles FR) et echappement HTML (XSS-safe).
- `app/error_messages.py` : traduction des erreurs HTTP/RFC 9457 en messages clairs et actionnables avec diagnostic technique repliable.
- `app/summary_mapper.py` : normalisation du contrat `DashboardSummary` (`services/dashboard`).
- `app/theme.py` : Design System scandinave LivingDesign (tokens CSS, typographie, accessibilite WCAG, responsive, badges).
- `app/components/` :
  - `ui_kit.py` : primitives UI reutilisables et echappees (en-tetes, etats vides, bannieres d'erreur, barres de progression semantiques, puces).
  - `auth_sidebar.py` : connexion JWT, suivi de validite de session, renouvellement, roles RBAC et mode jeton manuel.
  - `tab_overview.py` : Vue 1 — Vue d'ensemble temps reel (`GET /api/v1/dashboard/summary`), graphiques horaires et alertes.
  - `tab_orders.py` : Vue 2 — Commandes (mode cartes/tableau, detail des articles) et creation Saga avec `Idempotency-Key`.
  - `tab_catalog.py` : Vue 3 — Catalogue GraphQL pagine, filtres multicriteres, badges de remise et mutations tarif/statut.
  - `tab_logistics.py` : Vue 4 — Occupation des entrepots (barres colorees par seuil) et alertes de rupture filtrables.
  - `tab_observability.py` : Vue 5 — Sondes de sante en direct, barres de latence, liens Grafana/Prometheus et iframe.
  - `tab_assistant.py` : Vue 6 — Assistant Analytique IA (Gemini `gemini-3.1-flash-lite` + repli deterministe local ancre sur le RBAC).

## Demarrage local

```bash
GATEWAY_URL=http://localhost:8080 streamlit run services/dashboard-ui/streamlit_app.py
```
