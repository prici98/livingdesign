# Matrice des droits RBAC — LivingDesign

Cette matrice definit le controle d'acces par role (RBAC) applique a tous les microservices LivingDesign via `livingdesign_commons.security.require_role`.

## Les 5 roles applicatifs

| Role | Qui | Perimetre autorise |
|---|---|---|
| `admin` | Responsable plateforme | Tous les droits (lecture, ecriture, gestion utilisateurs et roles, observabilite) |
| `catalog_manager` | Equipe catalogue | Lecture et mutations du catalogue (produits, prix, statuts), lecture des stocks |
| `logistics` | Equipe logistique | Lecture des commandes, lecture et mise a jour des stocks et entrepots |
| `analyst` | Equipe BI / marketing | Lecture seule : commandes, catalogue, stocks, tableau de bord temps reel |
| `service_account` | Comptes techniques inter-services | Appels machine-to-machine authentifies par `X-API-Key` (ex. `orders` -> `inventory`, `payments`) |

## Matrice des permissions par endpoint

Legende : **L** = Lecture, **E** = Ecriture, **—** = Interdit (`403 Forbidden`).

| Endpoint / Action | `admin` | `catalog_manager` | `analyst` | `logistics` | `service_account` |
|---|---|---|---|---|---|
| `POST /v1/auth/login`, `POST /v1/auth/refresh` | Public | Public | Public | Public | Public |
| `POST /v1/admin/users`, `POST /v1/admin/roles` | E | — | — | — | — |
| `GET /v1/orders`, `GET /v1/orders/{id}` | L | — | L | L | L |
| `POST /v1/orders` | E | — | — | — | E |
| `GraphQL` : queries catalogue (`product`, `products`, `searchProducts`) | L | L | L | L | L |
| `GraphQL` : mutations catalogue (`createProduct`, `updateProductPrice`, `setProductStatus`) | E | E | — | — | — |
| `GET /v1/stock/{product_id}`, `GET /v1/stock/low-stock` | L | L | L | L | L |
| `GET /v1/reservations/{id}`, `GET /v1/reservations/order/{order_id}` | L | — | L | L | L |
| `POST /v1/reservations`, `/commit`, `/release` | E | — | — | — | E |
| `GET /v1/warehouses`, `GET /v1/warehouses/fill-rate` | L | — | L | L | — |
| `POST /v1/payments` | E | — | — | — | E |
| `GET /v1/payments/{id}`, `GET /v1/payments/order/{order_id}` | L | — | L | — | L |
| `GET /v1/dashboard/summary` | L | L | L | L | — |

## Regles de securite appliquees

1. **Authentification (`401 Unauthorized`)** : tout appel sans jeton Bearer JWT (ou `X-API-Key` valide) ou avec un jeton expire est rejete et journalise.
2. **Autorisation (`403 Forbidden`)** : tout appel authentifie dont le role ne figure pas dans la matrice est rejete et journalise avec la date, l'utilisateur (`sub`) et l'action demandee.
3. **Principe du moindre privilege** : en cas d'absence de role explicite, l'acces est refuse par defaut.
4. **Zero donnee sensible dans le JWT** : le jeton contient uniquement `sub` (ID utilisateur), `roles`, `type` et `exp` (15 minutes).
