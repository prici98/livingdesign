-- =============================================================================
--  Migration 002 — corriger la cible de orders.create_month_partition()
-- =============================================================================
--  Dans la version initiale de la migration 001, create_month_partition()
--  referencait encore "orders.orders_partitioned" apres son renommage en
--  "orders.orders". Cette migration idempotente corrige la fonction sur les
--  bases ayant deja applique 001.
-- =============================================================================

SET search_path = orders;

CREATE OR REPLACE FUNCTION create_month_partition(p_month date) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_start date := date_trunc('month', p_month)::date;
    v_end   date := (date_trunc('month', p_month) + interval '1 month')::date;
    v_name  text := format('orders_%s', to_char(v_start, 'YYYY_MM'));
BEGIN
    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS orders.%I PARTITION OF orders.orders '
        'FOR VALUES FROM (%L) TO (%L)',
        v_name, v_start, v_end);
END $$;
