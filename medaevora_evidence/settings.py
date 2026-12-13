"""Resolve branded public environment variables with compatibility aliases."""

from os import environ

PRODUCT_NAME = "MedAevora Evidence"


def env(name: str, default: str | None = None) -> str | None:
    current = f"MEDAEVORA_EVIDENCE_{name}"
    if current in environ:
        return environ[current]
    return environ.get(f"METASEARCH_{name}", default)
