# infra/observability/ — supervision (Prometheus + Grafana)

| Outil | Adresse | Rôle |
|---|---|---|
| Prometheus | http://localhost:9090 | Lit les métriques toutes les 15 s ; onglet **Targets** (qui répond), onglet **Alerts** (règles) |
| Grafana | http://localhost:3000 | Tableaux de bord ; lecture sans connexion, `admin` / `GRAFANA_ADMIN_PASSWORD` pour modifier |
| kafka-exporter | (interne, port 9308) | Offsets de chaque topic Kafka → débit par topic |

D'où viennent les métriques :
- **Kafka** : `kafka-exporter` (messages par topic) ;
- **job Spark Streaming** : il calcule lui-même son lag (dernier offset Kafka − dernier offset traité), son débit, la
  durée de ses lots et les événements ignorés par le watermark, sur `spark-streaming:9108/metrics`.
  Spark ne publie pas sa position dans un « consumer group » Kafka : un exporter ne peut donc pas mesurer son retard ;
- **services** : chaque service expose `/metrics` (requêtes et temps de réponse) ; `dashboard` le fait déjà.
- **PostgreSQL `analytics`** : Grafana lit directement les alertes et les agrégats (rôle `analytics_svc`).

## Le tableau de bord « LivingDesign — Flux temps réel »

Grafana → Dashboards → LivingDesign. Rafraîchi toutes les 10 s.
- Requêtes de streaming actives, lag total, messages par seconde par topic, lag par requête
- Événements reçus et traités par seconde, événements ignorés (watermark), durée des lots
- Indicateurs logistiques : alertes de rupture de la dernière heure, délai moyen de détection, remplissage des entrepôts
- Commandes par minute et dernières alertes

## Règles d'alerte (`prometheus/alerts.yml`)

| Alerte | Se déclenche quand |
|---|---|
| `StreamingLagEleve` | plus de 1 000 messages en attente pendant 2 min |
| `StreamingRequeteArretee` | une requête Spark s'est arrêtée |
| `StreamingInjoignable` | le job Spark ne répond plus |
| `EvenementsTropEnRetard` | plus de 50 événements ignorés par le watermark en 5 min |
| `ServiceIndisponible` | un service ne répond plus depuis 1 min |
| `ServiceErreurs5xx` | plus de 5 % d'erreurs serveur sur un service |

## Démonstration pour la soutenance : le lag qui monte puis redescend

1. Ouvrir le tableau de bord, lancer `uv run python data-platform/streaming/producer.py --seconds 300 --rate 50`
2. Arrêter le job : `docker compose -f infra/docker-compose.yml stop spark-streaming`
   → le panneau « Lag » ne bouge plus puis Prometheus passe `StreamingInjoignable` en alerte (onglet Alerts, après 1 min)
3. Relancer : `docker compose -f infra/docker-compose.yml start spark-streaming`
   → le job rattrape son retard : « traités par seconde » dépasse « reçus », le lag redescend à 0.
