"""Gestion de la connexion PostgreSQL pour le schema inventory (role inventory_svc)."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


@contextmanager
def get_db_connection(dsn: str) -> Iterator[psycopg.Connection]:
    """Ouvre une connexion PostgreSQL transactionnelle avec row_factory=dict_row."""
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        yield conn
