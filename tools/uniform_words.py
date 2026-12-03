"""Construct closed kernel terms for the independent frame proofs."""
from functools import lru_cache


def data(tag, *fields):
    tail = "()"
    for field in reversed(fields):
        tail = f"({field},{tail})"
    return f"(.{tag},{tail})"


def applications(fn, *args):
    for arg in args:
        fn = f"({fn} {arg})"
    return fn


@lru_cache(maxsize=2048)
def word(n, width):
    if n < 0 or n.bit_length() > width:
        raise ValueError("frozen input exceeds its declared width")
    tail = data("WNil")
    for i in reversed(range(width)):
        tail = data("WCon", data("True" if (n >> i) & 1 else "False"), tail)
    return tail


@lru_cache(maxsize=8)
def natural(value):
    term = data("Zero")
    for _ in range(value):
        term = data("Succ", term)
    return term
