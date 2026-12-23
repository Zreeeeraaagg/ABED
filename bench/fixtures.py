"""Deterministic public test data, reproducible on CPython 3.12."""

from random import Random

SIZES = (0, 1, 4096, 4097, 256 << 10, 1 << 20, 8 << 20)


def payload(size: int) -> bytes:
    return Random(501).randbytes(size)
