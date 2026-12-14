"""Export mapping and extraction errors."""

from __future__ import annotations


class ExportError(ValueError):
    """Raised when export cannot complete faithfully."""

    def __init__(self, message: str, *, issues: list[str] | None = None) -> None:
        super().__init__(message)
        self.issues = list(issues or [message])
