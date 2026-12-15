"""footcheck: check tables extracted from PDFs, OCR or LLMs against their own totals."""

__version__ = "0.1.0"

from .engine import Fix, Relation, Result, analyze  # noqa: E402
from .table import Table, from_rows, load  # noqa: E402

__all__ = ["Fix", "Relation", "Result", "analyze", "Table", "from_rows", "load", "__version__"]
