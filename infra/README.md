# infra/ — infrastructure Docker et observabilité

- `docker-compose.yml` : point d'entrée unique (`docker compose -f infra/docker-compose.yml up -d --build`). Déclare PostgreSQL 16, MongoDB 7, Kafka KRaft, Spark Structured Streaming, SeaweedFS (S3) et le profil `lakehouse`, et inclut automatiquement les fichiers de `compose/`.
- `compose/services.yml` : les microservices (`orders`, `inventory`, `payments`, `catalog`, `auth`, `dashboard`), l'API Gateway NGINX (`gateway`) et l'interface Streamlit (`dashboard-ui`).
- `compose/observability.yml` : la pile de supervision (`kafka-exporter`, `prometheus`, `grafana`).
- `.env.example` : modèle des variables d'environnement ; à copier en `infra/.env` (jamais committé).
- `observability/` : configuration Prometheus (`prometheus.yml`, `alerts.yml`) et provisioning/dashboards Grafana.
