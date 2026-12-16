# Matrice des droits RBAC — LivingDesign

Cette matrice definit le controle d'acces par role (RBAC) applique a la Gateway NGINX (`auth_request` -> `401`) et a tous les microservices LivingDesign via `livingdesign_commons.security.require_role` (`403`).

## Les 6 roles applicatifs

| Role | Qui | Perimetre autorise |
|---|---|---|
| `admin` | Responsable plateforme | Tous les droits (lecture, ecriture, gestion utilisateurs et roles, observabilite) |
| `catalog_manager` | Equipe catalogue | Lecture et mutations du catalogue (produits, prix, statuts), lecture des stocks |
| `logistics` | Equipe logistique | Lecture des commandes, lecture et mise a jour des stocks et entrepots |
| `analyst` | Equipe BI / marketing | Lecture seule : commandes, catalogue, stocks, tableau de bord temps reel |
| `service_account` | Comptes techniques inter-services | Appels machine-to-machine authentifies par `X-API-Key` (ex. `orders` -> `inventory`, `payments`) |
| `customer` | Client boutique en ligne | Consultation publique du catalogue (sans connexion requise), creation de commande et lecture uniquement de ses propres commandes (apres login JWT) |

## Matrice des permissions par endpoint

Legende : **L** = Lecture, **E** = Ecriture, **L (soi)** / **E (soi)** = limite strictement au `customer_id` du client connecte, **—** = Interdit (`403 Forbidden`).

| Endpoint / Action | `admin` | `catalog_manager` | `analyst` | `logistics` | `service_account` | `customer` |
|---|---|---|---|---|---|---|
| `POST /v1/auth/login`, `POST /v1/auth/refresh` | Public | Public | Public | Public | Public | Public |
| `POST /v1/admin/users`, `POST /v1/admin/roles` | E | — | — | — | — | — |
| `GET /v1/orders`, `GET /v1/orders/{id}` | L | — | L | L | L | L (soi) |
| `POST /v1/orders` | E | — | — | — | E | E (soi) |
| `GraphQL` : queries catalogue (`product`, `products`, `categories`, `searchProducts`) | L | L | L | L | L | Public / L |
| `GraphQL` : mutations catalogue (`createProduct`, `updateProductPrice`, `setProductStatus`) | E | E | — | — | — | — |
| `GET /v1/stock/{product_id}`, `GET /v1/stock/low-stock` | L | L | L | L | L | — |
| `POST /v1/stock`, `PUT /v1/inventory/{id}` | E | — | — | E | E | — |
| `GET /v1/reservations/{id}`, `GET /v1/reservations/order/{order_id}` | L | — | L | L | L | — |
| `POST /v1/reservations`, `/commit`, `/release` | E | — | — | — | E | — |
| `GET /v1/warehouses`, `GET /v1/warehouses/fill-rate` | L | — | L | L | — | — |
| `POST /v1/payments` | E | — | — | — | E | — |
| `GET /v1/payments/{id}`, `GET /v1/payments/order/{order_id}` | L | — | L | — | L | — |
| `GET /v1/dashboard/summary`, `GET /v1/dashboard/alerts` | L | L | L | L | — | — |

## Regles de securite appliquees

1. **Authentification a l'API Gateway (`401 Unauthorized`)** : NGINX controle les jetons Bearer JWT et cles `X-API-Key` via `auth_request /_auth_verify` (`auth:8005/v1/auth/verify`) sur toutes les routes privees. Les utilisateurs internes doivent se connecter des l'entree ; les clients consultent le catalogue sans connexion et se connectent au moment de commander.
2. **Autorisation dans chaque service (`403 Forbidden`)** : tout appel authentifie dont le role est insuffisant — ou un `customer` tentant d'acceder aux commandes d'un autre client — est rejete en `403` et journalise avec la date, l'utilisateur (`sub`) et l'action demandee.
3. **Principe du moindre privilege** : en cas d'absence de role explicite, l'acces est refuse par defaut.
4. **Zero donnee sensible dans le JWT** : le jeton contient uniquement `sub` (ID utilisateur), `roles`, `type`, `exp` (15 minutes) et `customer_id` (entier non-PII pour le role `customer`), jamais d'email ni d'adresse.
