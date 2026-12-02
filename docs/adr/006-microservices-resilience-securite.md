# ADR-006 — Architecture microservices, FastAPI/Strawberry, resilience et securite RBAC
**Statut** : acceptee

## Contexte
Le volet 3 du cahier des charges exige une plateforme decoupee en microservices autonomes (au moins 3, ici 5 : `orders`, `inventory`, `payments`, `catalog`, `auth`), une API Gateway unique, des mecanismes de resilience (timeout, retry, circuit breaker, bulkhead), une coherence distribuee par pattern Saga + idempotence, et un controle d'acces RBAC par JWT + cles API.

## Options etudiees
| Option | Points forts | Points faibles |
|---|---|---|
| **Monolithe modulaire Django/FastAPI** | Deploiement unique, transactions SQL locales simples | Ne repond pas a l'exigence de scalabilite independante par domaine ni d'isolation stricte des bases |
| **Microservices FastAPI + Strawberry GraphQL + NGINX Gateway** | Ecosysteme Python homogene avec le volet Data/Spark, validation Pydantic v2 native, performances ASGI, Clean Architecture identique sur les 5 services | Necessite l'orchestration Saga, l'idempotence et la gestion de la resilience reseau |
| **Microservices Spring Boot / Kong Gateway** | Tres mature en entreprise | Double stack technologique (Java + Python) et empreinte memoire trop lourde pour une demo locale Docker |

## Decision
1. **Stack et Clean Architecture uniforme sur les 5 services** :
   - **FastAPI + Pydantic v2** pour les services REST (`orders`, `inventory`, `payments`, `auth`) et **Strawberry GraphQL** pour `catalog`.
   - Chaque service suit strictement la meme arborescence modulaire (`api`, `schemas`, `services`, `domain`, `repositories`, `models`, `clients`, `events`, `core`, `db`) avec inversion des dependances (`Protocol`), permettant de tester 100 % de la logique metier et HTTP sans base de donnees demarree.
   - Images Docker `python:3.12-slim` executees sous utilisateur non-root (`appuser`).

2. **Coherence distribuee (Saga + Idempotence + Verrou pessimiste)** :
   - `orders` orchestre la Saga : `catalog` (prix officiels) -> `inventory` (`POST /v1/reservations`) -> `payments` (`POST /v1/payments`) -> `inventory` (`/commit` si succes ou `/release` si echec).
   - `inventory` verrouille les lignes de stock via `SELECT ... FOR UPDATE` pour eliminer toute survente concurrente (*overselling*).
   - `payments` garantit l'idempotence atomique via `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`.
   - `orders` publie l'evenement `order-created` sur Kafka (`livingdesign.orders`) strictement valide contre `contracts/events/order-created.schema.json`.

3. **Resilience des appels sortants (`orders/app/clients/resilience.py`)** :
   - **Timeout** (`httpx`, 3 s par defaut), **Retry** avec backoff exponentiel sur erreurs transitoires (5xx/reseau uniquement, jamais sur 4xx metier), **Bulkhead** (`BoundedSemaphore` isolant chaque service aval) et **Circuit Breaker** (`CLOSED -> OPEN -> HALF_OPEN -> CLOSED`, fail-fast en `503` RFC 9457).

4. **Securite JWT, RBAC et API Gateway NGINX** :
   - Module partage `livingdesign_commons.security` : hachage `bcrypt`, jetons JWT HS256 (15 min, sans donnees sensibles) et dependance reutilisable `require_role(...)` journalisant chaque refus `401` et `403`.
   - Comptes techniques inter-services authentifies par `X-API-Key` (`service_account`).
   - API Gateway **NGINX** (`gateway/nginx.conf`, port 8080) : point d'entree unique `/api/...`, rate limiting (`20 req/s`, HTTP `429`), logs JSON et propagation des en-tetes de securite et d'idempotence.

## Consequences
- (+) Chaque service peut etre teste, deploye et scale independamment tout en respectant le principe du moindre privilege (un role PostgreSQL et un role RBAC par domaine).
- (+) Les 4 demonstrations critiques du jury (Saga/compensation, idempotence, ouverture du circuit breaker, refus `401`/`403`) sont entierement automatisees dans la suite `pytest`.
- (−) La latence d'une commande combine trois appels reseau synchrones ; le bulkhead et le circuit breaker empechent toutefois toute panne en cascade.
