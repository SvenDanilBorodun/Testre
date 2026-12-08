# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The fuzz generator both sides replay (splitmix64), and FNV-1a over 32-bit words (the vector hash)."""

from __future__ import annotations

M64 = (1 << 64) - 1
FNV_OFFSET = 2166136261
FNV_PRIME = 16777619


class SplitMix64:
    """splitmix64: the C runner (``kernel_vectors.c``) replays the same stream from the same seed."""

    def __init__(self, seed: int):
        self.state = seed & M64

    def next(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & M64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """0 … n − 1 (n ≥ 1)."""
        return self.next() % n

    def between(self, lo: int, hi: int) -> int:
        """lo … hi inclusive."""
        return lo + self.below(hi - lo + 1)


class Fnv1a:
    """FNV-1a, one round per 32-bit output word (the guard runner's hash; a negative word as its
    two's-complement u32)."""

    def __init__(self):
        self.value = FNV_OFFSET

    def mix(self, word: int):
        self.value = ((self.value ^ (word & 0xFFFFFFFF)) * FNV_PRIME) & 0xFFFFFFFF

    def hex(self) -> str:
        return f"{self.value:08x}"
