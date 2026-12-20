"""Kernel errors. Product adapters re-export ``CoachError`` unchanged."""

from __future__ import annotations


class CoachError(RuntimeError):
    def __init__(self, kind: str, message: str, excerpt: str = ""):
        super().__init__(message)
        self.kind = kind
        self.excerpt = excerpt
