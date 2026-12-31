"""Compare two tables by one or more key columns."""

from .core import diff
from .readers import diff_files

__all__ = ["diff", "diff_files"]
