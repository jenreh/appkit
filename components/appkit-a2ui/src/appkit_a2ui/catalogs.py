"""Catalog loading: the SDK's basic catalog and the appkit Mantine catalog."""

import copy
import json
import logging
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

from a2ui.catalog_transformers import ComponentPruningTransformer
from a2ui.core import CatalogApi
from a2ui.core.basic_catalog import BasicCatalog
from a2ui.processor import FileSystemCatalogProvider

from appkit_a2ui.constants import (
    A2UI_VERSION,
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
)

logger = logging.getLogger(__name__)

MANTINE_CATALOG_PATH = (
    Path(__file__).parent / "catalogs" / "appkit_mantine" / "catalog.json"
)
DEFAULT_CATALOG_IDS: tuple[str, ...] = (APPKIT_MANTINE_CATALOG_ID, BASIC_CATALOG_ID)


class UnknownCatalogError(ValueError):
    """Raised when a catalog id is not one of the bundled catalogs."""


@lru_cache(maxsize=1)
def basic_catalog() -> CatalogApi:
    """The SDK's A2UI v1.0 basic catalog."""
    return BasicCatalog(A2UI_VERSION)


@lru_cache(maxsize=1)
def mantine_catalog() -> CatalogApi:
    """The appkit Mantine catalog loaded from the shipped JSON."""
    return FileSystemCatalogProvider(str(MANTINE_CATALOG_PATH)).load()


def mantine_catalog_json() -> dict[str, Any]:
    """A copy of the Mantine catalog document (single source for the renderer)."""
    return copy.deepcopy(_mantine_catalog_document())


@lru_cache(maxsize=1)
def _mantine_catalog_document() -> dict[str, Any]:
    return json.loads(MANTINE_CATALOG_PATH.read_text(encoding="utf-8"))


def get_catalog(catalog_id: str, components: Sequence[str] | None = None) -> CatalogApi:
    """Resolve a bundled catalog by id, optionally pruned to ``components``."""
    if catalog_id == BASIC_CATALOG_ID:
        catalog = basic_catalog()
    elif catalog_id == APPKIT_MANTINE_CATALOG_ID:
        catalog = mantine_catalog()
    else:
        msg = f"Unknown A2UI catalog '{catalog_id}'."
        raise UnknownCatalogError(msg)
    if components is None:
        return catalog
    return ComponentPruningTransformer(list(components)).transform(catalog)


def resolve_catalogs(
    catalog_ids: Sequence[str] | None = None,
    components: Mapping[str, Sequence[str]] | None = None,
) -> list[CatalogApi]:
    """Resolve several catalogs; ``components`` prunes per catalog id."""
    ids = list(catalog_ids) if catalog_ids else list(DEFAULT_CATALOG_IDS)
    prune = components or {}
    return [get_catalog(i, prune.get(i)) for i in ids]
