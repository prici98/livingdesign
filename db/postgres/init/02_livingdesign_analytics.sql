-- =============================================================================
--  02 — Schéma "analytics" : les résultats du streaming (volet 4)
-- =============================================================================
--  Le job Spark Structured Streaming écrit ici ses agrégats par minute et ses
--  alertes ; l'API du tableau de bord les lit. Un rôle dédié, analytics_svc,
--  comme pour chaque service.
--
--  Ce fichier est exécuté automatiquement sur une base NEUVE (il est dans init/).
--  Sur une base existante, on le lance avec : uv run python db/postgres/analytics/setup_analytics.py
--  Il est donc écrit pour pouvoir être relancé sans erreur (IF NOT EXISTS partout).
-- =============================================================================

SET client_min_messages = warning;   -- pas de message "existe déjà" quand on relance

\getenv analytics_pw ANALYTICS_DB_PASSWORD

-- Créer le rôle seulement s'il n'existe pas. \gexec exécute le texte produit par
-- le SELECT : s'il ne renvoie aucune ligne (rôle déjà là), rien n'est exécuté.
SELECT format('CREATE ROLE analytics_svc LOGIN PASSWORD %L', :'analytics_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analytics_svc') \gexec

-- À chaque exécution, le mot de passe est réaligné sur celui de infra/.env : si la
-- valeur a changé dans .env, relancer le script de mise en place suffit.
ALTER ROLE analytics_svc PASSWORD :'analytics_pw';

GRANT CONNECT ON DATABASE :"DBNAME" TO analytics_svc;
ALTER ROLE analytics_svc SET search_path = analytics;
CREATE SCHEMA IF NOT EXISTS analytics AUTHORIZATION analytics_svc;

SET ROLE analytics_svc;
SET search_path = analytics;

-- Commandes et chiffre d'affaires par fenêtre d'une minute (onglet Vue d'ensemble).
-- Clé = début de fenêtre : réécrire la même fenêtre la met à jour (idempotent).
CREATE TABLE IF NOT EXISTS orders_per_minute (
    window_start   TIMESTAMPTZ PRIMARY KEY,
    window_end     TIMESTAMPTZ NOT NULL,
    orders         INTEGER NOT NULL CHECK (orders >= 0),
    paid_orders    INTEGER NOT NULL CHECK (paid_orders >= 0),
    revenue_cents  BIGINT  NOT NULL CHECK (revenue_cents >= 0),     -- commandes payées seulement
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Vues de pages par catégorie et par minute (marketing, onglet Vue d'ensemble).
CREATE TABLE IF NOT EXISTS category_views_per_minute (
    window_start  TIMESTAMPTZ NOT NULL,
    window_end    TIMESTAMPTZ NOT NULL,
    category      TEXT NOT NULL,
    views         INTEGER NOT NULL CHECK (views >= 0),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (window_start, category)
);

-- Alertes temps réel (onglets Vue d'ensemble et Logistique).
-- alert_id est déterministe : rejouer un lot après une panne ne crée pas de doublon.
CREATE TABLE IF NOT EXISTS alerts (
    alert_id      TEXT PRIMARY KEY,
    alert_type    TEXT NOT NULL CHECK (alert_type IN ('LOW_STOCK', 'ORDER_SPIKE')),
    severity      TEXT NOT NULL CHECK (severity IN ('WARNING', 'CRITICAL')),
    product_id    INTEGER,
    warehouse_id  INTEGER,
    message       TEXT NOT NULL,
    value         INTEGER NOT NULL,
    threshold     INTEGER NOT NULL,
    occurred_at   TIMESTAMPTZ NOT NULL,           -- heure de l'événement qui a déclenché l'alerte
    detected_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()   -- heure de détection par Spark
);
CREATE INDEX IF NOT EXISTS idx_alerts_detected ON alerts (detected_at DESC);

-- Délai entre l'événement et sa détection : la mesure "temps réel" à montrer au jury.
CREATE OR REPLACE VIEW alert_latency AS
SELECT alert_type,
       count(*)                                                           AS alerts,
       round(avg(extract(epoch FROM detected_at - occurred_at))::numeric, 2) AS avg_seconds,
       round(max(extract(epoch FROM detected_at - occurred_at))::numeric, 2) AS max_seconds
FROM alerts
GROUP BY alert_type;

RESET ROLE;
