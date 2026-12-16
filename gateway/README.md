# gateway/ — API Gateway (NGINX)

Point d'entree unique (`http://localhost:8080`) :
- Routage `/api/...` vers les 6 microservices (`auth`, `orders`, `inventory`, `payments`, `catalog`, `dashboard`).
- Controle des jetons JWT et `X-API-Key` a la Gateway via `auth_request /_auth_verify` (`auth:8005/v1/auth/verify`) renvoyant HTTP `401` RFC 9457 sur toutes les routes privees (`/api/v1/admin`, `/api/v1/orders`, `/api/v1/stock|reservations|warehouses|inventory`, `/api/v1/payments`, `/api/v1/dashboard`).
- Routes publiques : `/health`, `/api/v1/auth/login`, `/api/v1/auth/refresh`, et les lectures catalogue `/api/graphql` (les mutations GraphQL et jetons invalides sont bloques par `catalog-service`).
- Limitation de debit (`20 req/s` par IP, HTTP `429`).
