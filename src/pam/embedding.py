"""Optional, dependency-free local embedding and hybrid reranking."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from typing import Protocol

from pam.models import normalize_text


class EmbeddingProvider(Protocol):
    name: str
    dimensions: int

    def embed(self, text: str) -> Sequence[float]: ...


class HashingEmbeddingProvider:
    """Deterministic local feature hashing over word and character n-grams."""

    name = "hashing-v1"

    def __init__(self, dimensions: int = 384) -> None:
        if dimensions < 64:
            raise ValueError("embedding dimensions must be at least 64")
        self.dimensions = dimensions

    def embed(self, text: str) -> tuple[float, ...]:
        normalized = normalize_text(text)
        features = normalized.split()
        compact = normalized.replace(" ", "")
        features.extend(
            compact[index : index + 3] for index in range(max(0, len(compact) - 2))
        )
        vector = [0.0] * self.dimensions
        for feature in features:
            value = int.from_bytes(
                hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            )
            vector[value % self.dimensions] += -1.0 if value & 1 else 1.0
        norm = math.sqrt(sum(item * item for item in vector))
        if norm:
            vector = [item / norm for item in vector]
        return tuple(vector)


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("embedding vectors must have equal dimensions")
    raw = sum(a * b for a, b in zip(left, right, strict=True))
    return max(0.0, min(1.0, raw))
