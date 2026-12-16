# services/storefront/ — Boutique Client LivingDesign (Storefront, port 8502)

Interface e-commerce publique destinee aux clients finaux, consommant exclusivement l'API Gateway NGINX (`http://gateway:8080`).

## Authentification et securite
- **Consultation libre du catalogue** : les appels GraphQL `products` sont anonymes (aucun login requis pour parcourir la boutique). La disponibilite stock par produit est recuperee cote serveur via `X-API-Key` (`service_account`).
- **Connexion client JWT pour commander** : les clients se connectent via `POST /api/v1/auth/login` (role `customer`). Les appels `POST /api/v1/orders` et `GET /api/v1/orders` envoient exclusivement `Authorization: Bearer <JWT>` (controle 401 a la Gateway NGINX, controle 403 et filtrage strict sur les propres commandes dans `orders`).

## Fonctionnalites
- **Boutique** : recherche, filtrage par collection et budget, affichage exclusif des produits `ACTIVE` avec stock PostgreSQL en direct et selection automatique de l'entrepot le mieux approvisionne.
- **Panier & Commande reelle** : ajout/retrait d'articles, calcul TTC, alerte plafond 3 000 EUR (ADR-001) et soumission via la vraie Saga `POST /api/v1/orders` (decrementation stock + publication Kafka vers Spark Streaming et Back-Office).
- **Mes commandes** : historique filtre strictement sur le client connecte (role `customer`), avec noms produits resolus.

## Demarrage
```bash
docker compose -f infra/docker-compose.yml up -d --build storefront
# Puis ouvrir http://localhost:8502
```
