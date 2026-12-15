# services/storefront/ — Boutique Client LivingDesign (Storefront, port 8502)

Interface e-commerce publique destinee aux clients finaux, consommant exclusivement l'API Gateway NGINX (`http://gateway:8080`) selon un pattern BFF (`X-API-Key` conserve cote serveur, jamais expose au navigateur).

## Fonctionnalites
- **Boutique** : recherche, filtrage par collection et budget, affichage exclusif des produits `ACTIVE` avec stock PostgreSQL en direct (`GET /api/v1/stock/{product_id}`) et selection automatique de l'entrepot le mieux approvisionne.
- **Panier & Commande reelle** : ajout/retrait d'articles, calcul TTC, alerte plafond 3 000 EUR (ADR-001) et soumission via la vraie Saga `POST /api/v1/orders` (decrementation stock + publication Kafka vers Spark Streaming et Back-Office).
- **Mes commandes** : historique filtre sur le seul client selectionne avec noms produits resolus.

## Demarrage
```bash
docker compose -f infra/docker-compose.yml up -d --build storefront
# Puis ouvrir http://localhost:8502
```
