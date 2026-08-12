"""Portable Agent Memory public API."""

from pam.config import PAMConfig
from pam.embedding import EmbeddingProvider, HashingEmbeddingProvider
from pam.errors import (
    AssetNotFoundError,
    ConfigValidationError,
    InvalidTransitionError,
    PackValidationError,
    PAMError,
    PermissionDeniedError,
    SkillValidationError,
)
from pam.models import (
    Asset,
    AssetKind,
    AssetStatus,
    Evidence,
    Feedback,
    MemoryKind,
    Scope,
)
from pam.schema import CANONICAL_ASSET_SCHEMA, CANONICAL_SCHEMA_VERSION, validate_asset_document
from pam.service import PAMService
from pam.store_protocol import (
    DataGovernanceStore,
    EmbeddingCacheStore,
    MaintenanceStore,
    Store,
    StoreCapabilities,
)

__all__ = [
    "Asset",
    "AssetKind",
    "AssetStatus",
    "Evidence",
    "Feedback",
    "EmbeddingProvider",
    "HashingEmbeddingProvider",
    "MemoryKind",
    "PAMConfig",
    "PAMError",
    "PAMService",
    "Store",
    "StoreCapabilities",
    "MaintenanceStore",
    "DataGovernanceStore",
    "EmbeddingCacheStore",
    "Scope",
    "AssetNotFoundError",
    "ConfigValidationError",
    "InvalidTransitionError",
    "PackValidationError",
    "PermissionDeniedError",
    "SkillValidationError",
    "CANONICAL_ASSET_SCHEMA",
    "CANONICAL_SCHEMA_VERSION",
    "validate_asset_document",
]

__version__ = "1.1.0"
