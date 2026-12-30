"""Local vector representation and cosine similarity for hybrid recall.

No external embedding service is required: texts are projected into a fixed
dimensional vector by stable hashing of the same CJK unigram/bigram and English
word tokens used by the FTS index. Hashing is deterministic across processes
(blake2b, never Python's salted ``hash``), L2-normalised, and cheap enough to
rebuild any time from authoritative files (the vector table lives in the
disposable ``.index.db`` cache).
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections import Counter

from app.domain.search import search_tokens


EMBEDDING_DIMS = 256


def embed_text(text: str, dims: int = EMBEDDING_DIMS) -> list[float]:
    """Return an L2-normalised hashed bag-of-tokens vector for ``text``."""

    tokens = search_tokens(text or "")
    vector = [0.0] * dims
    if not tokens:
        return vector
    counts = Counter(tokens)
    for token, count in counts.items():
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=16).digest()
        index = int.from_bytes(digest[:8], "big") % dims
        sign = 1.0 if digest[8] & 1 else -1.0
        # Sublinear term frequency keeps repeated names from dominating.
        vector[index] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


def cosine(first: list[float], second: list[float]) -> float:
    """Cosine similarity of two already-normalised vectors, clamped to [0, 1]."""

    if not first or len(first) != len(second):
        return 0.0
    score = sum(a * b for a, b in zip(first, second))
    if score <= 0.0:
        return 0.0
    return 1.0 if score > 1.0 else score


def pack_vector(values: list[float]) -> bytes:
    """Pack a vector as little-endian float32 bytes for the disposable cache."""

    return struct.pack(f"<{len(values)}f", *(float(value) for value in values))


def unpack_vector(blob: bytes, dims: int) -> list[float]:
    """Unpack a vector previously written by :func:`pack_vector`."""

    if not blob or len(blob) != dims * 4:
        return [0.0] * dims
    return list(struct.unpack(f"<{dims}f", blob))
