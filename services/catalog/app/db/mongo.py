"""Gestion du client MongoDB pour la collection catalog (utilisateur catalog_svc)."""

from functools import lru_cache

from pymongo import MongoClient
from pymongo.collection import Collection

from ..core.config import CatalogSettings


@lru_cache
def _get_mongo_client(uri: str) -> MongoClient:
    """Cree un client MongoClient partage (thread-safe avec pool de connexions interne)."""
    return MongoClient(uri, serverSelectionTimeoutMS=5000)


def get_catalog_collection(settings: CatalogSettings) -> Collection:
    """Retourne la collection MongoDB livingdesign.catalog."""
    client = _get_mongo_client(settings.mongo_uri)
    return client[settings.mongo_db][settings.catalog_collection]
