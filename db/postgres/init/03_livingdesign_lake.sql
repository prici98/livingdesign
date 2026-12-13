-- =============================================================================
--  Rôle "lake_reader" : lecture seule pour alimenter le Data Lake (volet 2)
-- =============================================================================
--  Le pipeline du lakehouse copie chaque jour les tables opérationnelles
--  (commandes, paiements, stock) dans la zone raw. Il le fait avec un rôle qui
--  ne peut QUE lire : il ne peut rien modifier, ni créer.
--
--  Exception assumée à la règle "un service ne lit que son schéma" : le lake
--  n'est pas un service métier, c'est une copie analytique. Voir ADR-005.
--
--  Exécuté automatiquement sur une base NEUVE (dossier init/).
--  Sur une base existante : uv run python db/postgres/lake/setup_lake_reader.py
--  Relançable sans erreur.
-- =============================================================================
SET client_min_messages = warning;

\getenv lake_pw LAKE_READER_DB_PASSWORD

SELECT format('CREATE ROLE lake_reader LOGIN PASSWORD %L', :'lake_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lake_reader') \gexec

-- À chaque exécution, le mot de passe est réaligné sur celui de infra/.env : si la
-- valeur a changé dans .env, relancer le script de mise en place suffit.
ALTER ROLE lake_reader PASSWORD :'lake_pw';

GRANT CONNECT ON DATABASE :"DBNAME" TO lake_reader;

-- USAGE = le droit d'entrer dans le schéma ; SELECT = le droit de lire les tables.
GRANT USAGE ON SCHEMA orders, inventory, payments TO lake_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA orders, inventory, payments TO lake_reader;

-- Les tables créées plus tard par ces services seront aussi lisibles
-- (par exemple les nouvelles partitions mensuelles des commandes).
ALTER DEFAULT PRIVILEGES FOR ROLE orders_svc    IN SCHEMA orders    GRANT SELECT ON TABLES TO lake_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE "inventory_svc" IN SCHEMA "inventory" GRANT SELECT ON TABLES TO lake_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE payments_svc  IN SCHEMA payments  GRANT SELECT ON TABLES TO lake_reader;

-- Jamais accès à auth (mots de passe hachés de l'équipe) ni à analytics.
