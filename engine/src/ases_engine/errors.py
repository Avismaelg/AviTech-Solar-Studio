"""Domain errors. An error is always reported as an error, never as zero (ERS Appendix A)."""

from __future__ import annotations


class EngineError(Exception):
    """Expected failure with a stable machine-readable code and a Spanish message for the UI."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
