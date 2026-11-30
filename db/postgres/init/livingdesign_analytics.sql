-- =============================================================================
--  LivingDesign — Schéma ANALYTICS (Volet 4 : temps réel & observabilité)
-- =============================================================================
--  Ce script crée le rôle analytics_svc, le schéma analytics et les tables
--  alimentées en continu par le job Spark Structured Streaming :
--    • orders_per_minute          : volume et chiffre d'affaires par fenêtre
--    • category_views_per_minute  : popularité des catégories par fenêtre
--    • alerts                     : alertes LOW_STOCK et ORDER_SPIKE détectées
--    • alert_latency              : vue mesurant le délai de détection temps réel
-- =============================================================================

\getenv analytics_pw ANALYTICS_DB_PASSWORD

-- 1. Rôle analytics_svc (idempotent si relancé par setup_analytics.py)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'analytics_svc') THEN
        CREATE ROLE analytics_svc LOGIN;
    END IF;
END
$$;

ALTER ROLE analytics_svc WITH PASSWORD :'analytics_pw';
GRANT CONNECT ON DATABASE :"DBNAME" TO analytics_svc;
ALTER ROLE analytics_svc SET search_path = analytics;

-- 2. Schéma analytics
CREATE SCHEMA IF NOT EXISTS analytics AUTHORIZATION analytics_svc;

SET ROLE analytics_svc;
SET search_path = analytics;

-- 3. Table des commandes par fenêtre de temps (1 minute)
CREATE TABLE IF NOT EXISTS orders_per_minute (
    window_start   TIMESTAMPTZ PRIMARY KEY,
    window_end     TIMESTAMPTZ NOT NULL,
    orders         INTEGER NOT NULL DEFAULT 0 CHECK (orders >= 0),
    paid_orders    INTEGER NOT NULL DEFAULT 0 CHECK (paid_orders >= 0),
    revenue_cents  BIGINT NOT NULL DEFAULT 0 CHECK (revenue_cents >= 0),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Table des vues de pages par catégorie et par minute
CREATE TABLE IF NOT EXISTS category_views_per_minute (
    window_start   TIMESTAMPTZ NOT NULL,
    window_end     TIMESTAMPTZ NOT NULL,
    category       TEXT NOT NULL,
    views          INTEGER NOT NULL DEFAULT 0 CHECK (views >= 0),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (window_start, category)
);

-- 5. Table des alertes temps réel (clés uniques pour déduplication exactly-once)
CREATE TABLE IF NOT EXISTS alerts (
    alert_id       TEXT PRIMARY KEY,
    alert_type     TEXT NOT NULL CHECK (alert_type IN ('LOW_STOCK', 'ORDER_SPIKE')),
    severity       TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    product_id     INTEGER,
    warehouse_id   INTEGER,
    message        TEXT NOT NULL,
    value          NUMERIC,
    threshold      NUMERIC,
    occurred_at    TIMESTAMPTZ NOT NULL,
    detected_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_alerts_detected ON alerts (detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_type     ON alerts (alert_type, occurred_at DESC);

-- 6. Vue analytique : calcul du délai moyen entre l'événement et sa détection
CREATE OR REPLACE VIEW alert_latency AS
SELECT
    alert_type,
    COUNT(*) AS total_alerts,
    ROUND(AVG(EXTRACT(EPOCH FROM (detected_at - occurred_at)))::numeric, 2) AS avg_latency_seconds,
    ROUND(MAX(EXTRACT(EPOCH FROM (detected_at - occurred_at)))::numeric, 2) AS max_latency_seconds
FROM alerts
GROUP BY alert_type;

RESET ROLE;
